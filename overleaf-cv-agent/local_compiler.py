"""Compile LaTeX to PDF on this machine, with no Overleaf account.

Used when CV_BACKEND=local. It needs a TeX engine on PATH, or the path to one in TEX_ENGINE.
Engines are tried in this order: pdflatex, xelatex.

The LaTeX comes from an AI, which may have read untrusted text such as a job posting, so it is
compiled defensively: shell escape off, an environment with only what TeX needs, and no reads of
files outside the TeX installation and the build folder. TeX Live 2025 and earlier still enforce
that with openin_any. TeX Live 2026 ignores openin_any, so this confines the process with Landlock
on Linux and sandbox-exec on macOS. MiKTeX is told, per process, to refuse unsafe input files.
LuaLaTeX and Tectonic are not supported: Lua code can read files and environment variables, and
Tectonic allows absolute paths even in its untrusted mode.
"""

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

ENGINES = ("pdflatex", "xelatex")
MAX_RUNS = 3  # pdflatex/xelatex rerun while the log asks for it, e.g. for \\ref labels
# Environment variables passed to the engine; everything else (API keys, cookies) is left out.
_KEEP_ENV = ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "TMPDIR",
             "LANG", "LC_ALL", "LC_CTYPE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "XDG_CACHE_HOME")
_KEEP_ENV_PREFIXES = ("TEXMF", "MIKTEX", "SOURCE_DATE_EPOCH")
# Never inherited: TEXMFOUTPUT widens what paranoid mode allows, TEXINPUTS adds folders TeX searches.
_DROP_ENV = ("TEXMFOUTPUT", "TEXINPUTS")
DEFAULT_TIMEOUT = 180  # seconds; the first run of MiKTeX may download packages
MAX_OUTPUT_BYTES = 50 * 1024 * 1024  # console output plus build folder; a one-page CV needs well under 1 MB
_POLL_SECONDS = 0.2


class TexEngineNotFound(RuntimeError):
    """No usable TeX engine was found."""


def install_hint(system: str = None) -> str:
    """How to install a TeX engine on this OS, in a few lines."""
    system = system or platform.system()
    if system == "Darwin":
        lines = [
            "  brew install --cask basictex     (then: sudo tlmgr install enumitem titlesec)",
        ]
    elif system == "Windows":
        lines = [
            "  winget install MiKTeX.MiKTeX     (installs missing LaTeX packages on first use)",
        ]
    else:
        lines = [
            "  sudo apt install texlive-latex-extra     (Fedora: sudo dnf install texlive-scheme-medium)",
        ]
    return "\n".join(
        ["Install a TeX engine, then try again:"]
        + lines
        + ["Open a new terminal (and restart your AI app) so it sees the new PATH.",
           "If it is installed somewhere PATH does not reach, set TEX_ENGINE to its full path in .env."]
    )


def engine_name(path: str) -> str:
    """'C:\\TeX\\bin\\pdflatex.exe' -> 'pdflatex'."""
    name = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def find_engine() -> str:
    """Returns the full path of the TeX engine to use, or raises TexEngineNotFound."""
    wanted = os.environ.get("TEX_ENGINE", "").strip().strip("'\"")
    if wanted:
        path = shutil.which(wanted)  # also checks that a full path is executable
        if path:
            path = os.path.abspath(path)
        else:
            raise TexEngineNotFound(f"TEX_ENGINE is set to '{wanted}', but no such program was found.\n" + install_hint())
        if engine_name(path) not in ENGINES:
            raise TexEngineNotFound(
                f"TEX_ENGINE '{wanted}' is not supported. Use one of: {', '.join(ENGINES)}."
            )
        return path
    for name in ENGINES:
        path = shutil.which(name)
        if path:
            return os.path.abspath(path)  # a relative PATH entry would break once cwd is the build folder
    raise TexEngineNotFound("CV_BACKEND=local needs a TeX engine, and none was found on PATH.\n" + install_hint())


def engine_command(engine: str, tex_file: str) -> list:
    """The command that compiles tex_file into a PDF next to it. Shell escape stays off."""
    return [engine, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", tex_file]


def _errors_from_log(log_text: str, limit: int = 12) -> str:
    """The '!' error lines of a TeX log, with the line that follows each one."""
    lines = log_text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if line.startswith("!") or line.startswith("error:"):
            out.extend(lines[i:i + 2])
        if len(out) >= limit:
            break
    return "\n".join(out[:limit])


def _put_env(env: dict, name: str, value: str) -> None:
    """Sets name, replacing any existing key that differs only by case."""
    for key in list(env):
        if key.upper() == name.upper() and key != name:
            del env[key]
            break
    env[name] = value


# MiKTeX reads MIKTEX_<app>_<section>_<value> before miktex.ini. The ini default is
# AllowUnsafeInputFiles=true, and the shorter MIKTEX_ALLOWUNSAFEINPUTFILES form is only
# consulted when the ini has no value, so it cannot turn the default off.
_MIKTEX_APPS = ("pdflatex", "pdflatexexe", "xelatex", "xelatexexe", "pdftex", "xetex", "tex", "miktex")


def _restrict_miktex(env: dict) -> None:
    for app in _MIKTEX_APPS:
        _put_env(env, f"MIKTEX_{app.upper()}_CORE_ALLOWUNSAFEINPUTFILES", "false")
        _put_env(env, f"MIKTEX_{app.upper()}_CORE_ALLOWUNSAFEOUTPUTFILES", "false")


def engine_env(build: str = None, engine: str = None) -> dict:
    """A minimal environment for the engine, with writes limited to the build folder.

    The engine's own folder goes first on PATH, so a TEX_ENGINE given as a full path still finds
    its helpers (xelatex runs xdvipdfmx) when that folder isn't on PATH.
    openin_any=p still blocks reads on TeX Live 2025 and earlier. TeX Live 2026 ignores it;
    confinement_problem() refuses to run that engine unless an OS sandbox is available.
    """
    env = {k: v for k, v in os.environ.items()
           if (k.upper() in _KEEP_ENV or k.upper().startswith(_KEEP_ENV_PREFIXES)) and k.upper() not in _DROP_ENV}
    if build:
        env["TEXMFOUTPUT"] = build
        # Generated bitmap fonts normally go to ~/.texlive*/texmf-var or /tmp/texfonts. Both are
        # outside the directory the sandbox allows writes to, so point them at the build folder.
        # That folder is deleted when the compile finishes.
        env["TEXMFVAR"] = build
        env["VARTEXFONTS"] = os.path.join(build, "fonts")
        # mktexpk creates its scratch directory with mktemp, which uses /tmp when TMPDIR is unset.
        # /tmp is not writable inside the sandbox, so the scratch directory has to be the build folder.
        for key in ("TMPDIR", "TEMP", "TMP"):
            _put_env(env, key, build)
    if engine:
        path_key = next((k for k in env if k.upper() == "PATH"), "PATH")
        env[path_key] = os.pathsep.join(p for p in (os.path.dirname(engine), env.get(path_key, "")) if p)
    env["openin_any"] = "p"
    env["openout_any"] = "p"
    _restrict_miktex(env)
    return env


# Directories a TeX engine may read: its own tree, the loader, and fontconfig. Not the home
# directory, not /tmp, and not /etc/passwd. The build folder is added separately and is the only
# place the engine may write.
_SYSTEM_READ_ROOTS = (
    "/usr", "/lib", "/lib64", "/bin",
    # Not all of /opt: other apps keep config and secrets there. Only the package managers' trees.
    "/opt/homebrew", "/opt/local",
    "/etc/texmf", "/etc/fonts", "/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/ld.so.conf.d",
    "/var/lib/texmf", "/var/cache/fontconfig",
    "/System", "/Library",
    "/private/etc/fonts", "/private/etc/texmf",
    "/dev/null", "/dev/urandom", "/dev/zero",
)
_IDENTITY_CACHE = {}


def _engine_identity(engine: str):
    """('miktex', None), ('texlive', year) or ('unknown', None). The result is cached."""
    if engine in _IDENTITY_CACHE:
        return _IDENTITY_CACHE[engine]
    kind, year = "unknown", None
    try:
        proc = subprocess.run([engine, "--version"], capture_output=True, timeout=60, env=engine_env(engine=engine))
        text = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        text = ""
    if "MiKTeX" in text:
        kind = "miktex"
    else:
        match = re.search(r"TeX Live (\d{4})", text)
        if match:
            kind, year = "texlive", int(match.group(1))
    _IDENTITY_CACHE[engine] = (kind, year)
    return kind, year


def _reads_blocked_by_engine(kind: str, year) -> bool:
    """True when the engine itself refuses to read arbitrary files, without help from the OS."""
    if kind == "miktex":
        return True  # _restrict_miktex turns AllowUnsafeInputFiles off for this process
    return kind == "texlive" and year is not None and year < 2026


def _linux_landlock_abi() -> int:
    if sys.platform != "linux":
        return 0
    machine = platform.machine().lower()
    if machine not in ("x86_64", "amd64", "aarch64", "arm64"):
        return 0
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        abi = libc.syscall(444, None, 0, 1)  # landlock_create_ruleset, VERSION flag
    except (OSError, AttributeError):
        return 0
    return int(abi) if abi > 0 else 0


def _sandbox_backend():
    """'landlock', 'sandbox-exec', or None when this OS cannot hide files from the engine."""
    if _linux_landlock_abi() >= 1:
        return "landlock"
    if sys.platform == "darwin" and shutil.which("sandbox-exec"):
        return "sandbox-exec"
    return None


def _unconfined_message(kind: str, year) -> str:
    if kind == "texlive" and year is not None and year >= 2026:
        why = (f"TeX Live {year} ignores openin_any, so a document can \\input or \\openin any file "
               "you can read, including keys and cookies.")
    else:
        why = "This TeX engine does not block reading files outside the build folder."
    return (why + " Linux confines the engine with Landlock and macOS with sandbox-exec; neither is "
            "available here. Install MiKTeX, which can refuse those reads, or compile on Linux or macOS.")


def confinement_problem(engine: str):
    """Why this engine must not compile untrusted LaTeX here, or None when it is safe to run."""
    if engine_name(engine) not in ENGINES:
        return None
    kind, year = _engine_identity(engine)
    if _reads_blocked_by_engine(kind, year) or _sandbox_backend() is not None:
        return None
    return _unconfined_message(kind, year)


def _existing_read_roots(engine: str, env: dict) -> list:
    """Absolute paths the engine may read. The build folder is not included."""
    found = [path for path in _SYSTEM_READ_ROOTS if os.path.exists(path)]
    engine_dir = os.path.dirname(os.path.abspath(engine))
    if engine_dir:
        found.append(engine_dir)
    kpse = os.path.join(engine_dir, "kpsewhich" + (".exe" if os.name == "nt" else ""))
    if not os.path.isfile(kpse):
        kpse = shutil.which("kpsewhich", path=env.get("PATH") or os.defpath)
    if kpse:
        try:
            proc = subprocess.run(
                [kpse, "--var-value=TEXMFHOME", "--var-value=TEXMFROOT", "--var-value=TEXMFDIST", "--var-value=TEXMFLOCAL",
                 "--var-value=TEXMFSYSVAR", "--var-value=TEXMFCNF"],
                capture_output=True, timeout=20, env=env,
            )
            for path in re.findall(r"/[^\s,:;{}!]+", proc.stdout.decode("utf-8", "replace")):
                if os.path.exists(path):
                    found.append(path)
        except (OSError, subprocess.TimeoutExpired):
            pass
    home = os.path.realpath(os.path.expanduser("~"))
    roots = []
    for path in found:
        real = os.path.realpath(path)
        # TEXMFHOME may live under the home directory; allow that tree only, never the home
        # directory itself, which would expose keys and cookies.
        if real in ("/", home):
            continue
        if real not in roots:
            roots.append(real)
    return roots


def _landlock_apply(build: str, read_roots: list) -> None:
    """Restricts this process to reading read_roots and reading and writing build. Linux only."""
    abi = _linux_landlock_abi()
    if abi < 1:
        raise OSError("Landlock is not available on this kernel")
    handled = 0x1fff  # ABI 1: execute, read, write, remove, create
    if abi >= 2:
        handled |= 1 << 13  # refer (rename across directories)
    if abi >= 3:
        handled |= 1 << 14  # truncate
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long

    class _RulesetAttr(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64)]

    class _PathBeneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]

    if ctypes.sizeof(_PathBeneath) != 12:
        raise OSError("unexpected landlock rule layout")
    attr = _RulesetAttr(handled)
    ruleset = libc.syscall(444, ctypes.byref(attr), ctypes.sizeof(attr), 0)
    if ruleset < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset")

    def allow(path: str, access: int, required: bool = False) -> None:
        try:
            parent = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            if required:
                raise
            return
        rule = _PathBeneath(access, parent)
        try:
            if libc.syscall(445, ruleset, 1, ctypes.byref(rule), 0) < 0:
                raise OSError(ctypes.get_errno(), f"landlock_add_rule {path}")
        finally:
            os.close(parent)

    # A file rule that includes directory-only rights (read a directory, create, remove) is
    # rejected with EINVAL, so files and directories get different masks.
    file_read = (1 << 0) | (1 << 2)  # execute, read file
    dir_read = file_read | (1 << 3)  # plus read directory
    # mktexpk opens /dev/null for write. A write bit on any other file would let a document
    # overwrite it, so only these devices get it.
    device_write = file_read | (1 << 1)  # plus write file
    if abi >= 3:
        device_write |= 1 << 14  # truncate
    for path in read_roots:
        if os.path.isdir(path):
            allow(path, dir_read)
        elif os.path.realpath(path) in ("/dev/null", "/dev/zero"):
            allow(path, device_write)
        else:
            allow(path, file_read)
    allow(build, handled, required=True)
    # Landlock refuses to sandbox a process that could still gain privileges through setuid.
    if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        raise OSError(ctypes.get_errno(), "PR_SET_NO_NEW_PRIVS")
    if libc.syscall(446, ruleset, 0) < 0:  # landlock_restrict_self
        os.close(ruleset)
        raise OSError(ctypes.get_errno(), "landlock_restrict_self")
    os.close(ruleset)


def exec_confined() -> None:
    """Apply the Landlock sandbox, then replace this process with the TeX engine."""
    build = os.environ.pop("CV_SANDBOX_BUILD")
    roots = json.loads(os.environ.pop("CV_SANDBOX_ROOTS"))
    cmd = json.loads(os.environ.pop("CV_SANDBOX_ARGV"))
    os.environ.pop("PYTHONPATH", None)
    try:
        _landlock_apply(build, roots)
    except OSError as exc:
        sys.stderr.write(f"Could not confine the TeX engine: {exc}\n")
        raise SystemExit(1) from exc
    os.execvpe(cmd[0], cmd, os.environ)


def _scheme_string(path: str) -> str:
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _seatbelt_filter(path: str) -> str:
    """sandbox-exec wants (subpath "dir") or (literal "file"), not a bare quoted path."""
    quoted = _scheme_string(path)
    kind = "subpath" if os.path.isdir(path) else "literal"
    return f"({kind} {quoted})"


def _seatbelt_profile(build: str, read_roots: list) -> str:
    reads = " ".join(_seatbelt_filter(path) for path in read_roots)
    folder = _scheme_string(build)
    return (
        "(version 1)\n"
        "(deny default)\n"
        "(allow process*)\n"
        "(allow signal)\n"
        "(allow sysctl-read)\n"
        "(allow mach-lookup)\n"
        "(allow file-ioctl)\n"
        "(allow file-read-metadata)\n"
        "(allow file-map-executable)\n"
        f"(allow file-read* {reads} (subpath {folder}))\n"
        f"(allow file-write* (subpath {folder}))\n"
    )


def _prepare_command(cmd: list, build: str, env: dict):
    """The command and environment to run, wrapped in an OS sandbox when this kernel has one.

    TeX Live 2026 and any engine that does not block reads itself is refused when no sandbox exists.
    """
    program = cmd[0]
    if engine_name(program) not in ENGINES:
        return cmd, env
    problem = confinement_problem(program)
    if problem:
        raise RuntimeError(problem)
    backend = _sandbox_backend()
    kind, year = _engine_identity(program)
    # Landlock is used even when the engine already blocks reads: that path is what CI runs, and it
    # still stops TeX Live 2026. sandbox-exec is only used when the engine does not block reads,
    # so a macOS profile problem cannot take down a TeX Live that openin_any already confines.
    use_sandbox = backend == "landlock" or (backend == "sandbox-exec" and not _reads_blocked_by_engine(kind, year))
    if not use_sandbox:
        return cmd, env
    roots = _existing_read_roots(program, env)
    if backend == "landlock":
        wrapped = dict(env)
        wrapped["CV_SANDBOX_BUILD"] = build
        wrapped["CV_SANDBOX_ROOTS"] = json.dumps(roots)
        wrapped["CV_SANDBOX_ARGV"] = json.dumps(cmd)
        # -I keeps the build folder (the working directory) and PYTHON* variables off sys.path, so a
        # document cannot plant a local_compiler.py there. This file is loaded by its absolute path.
        loader = (
            "import importlib.util as u; s = u.spec_from_file_location('local_compiler', {!r}); "
            "m = u.module_from_spec(s); s.loader.exec_module(m); m.exec_confined()"
        ).format(os.path.abspath(__file__))
        launcher = [sys.executable, "-I", "-c", loader]
        return launcher, wrapped
    if backend == "sandbox-exec":
        return ["sandbox-exec", "-p", _seatbelt_profile(build, roots), *cmd], env
    return cmd, env


TAIL_BYTES = 256 * 1024  # a runaway document can write gigabytes of log; only the end matters


def _tail(f) -> str:
    """The last TAIL_BYTES of a binary file object, decoded."""
    f.seek(0, os.SEEK_END)
    f.seek(max(0, f.tell() - TAIL_BYTES))
    return f.read().decode("utf-8", "replace")


def _read_log(build: str) -> str:
    path = os.path.join(build, "main.log")
    if not os.path.isfile(path):
        return ""
    with open(path, "rb") as f:
        return _tail(f)


FILE_OVERHEAD = 4096  # the smallest disk allocation; also bounds the number of files to about 12,800


def _folder_size(folder: str) -> int:
    """Disk used under folder, subfolders included (generated fonts go to build/fonts).

    Every file and folder counts as at least FILE_OVERHEAD, so thousands of tiny files hit the
    cap as surely as one big one.
    """
    total = 0
    for root, dirs, files in os.walk(folder):  # os.walk does not follow directory symlinks
        total += FILE_OVERHEAD * len(dirs)
        for name in files:
            try:
                # os.stat, not DirEntry.stat: on Windows the listing's size lags for files still being written.
                st = os.stat(os.path.join(root, name), follow_symlinks=False)
            except OSError:
                continue
            total += max(st.st_size, getattr(st, "st_blocks", 0) * 512, FILE_OVERHEAD)
    return total


def _kill_tree(proc) -> None:
    """Stops the engine and anything it started (xelatex runs xdvipdfmx)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(proc.pid, 9)
    except OSError:
        pass
    try:
        proc.kill()
    except OSError:
        pass
    proc.wait()


def _run_engine(cmd: list, build: str, env: dict, console, timeout: int) -> int:
    """Runs the engine in its own process group, stopping the whole group on timeout or runaway output."""
    name = engine_name(cmd[0])
    cmd, env = _prepare_command(cmd, build, env)
    kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(cmd, cwd=build, env=env, stdin=subprocess.DEVNULL, stdout=console,
                            stderr=subprocess.STDOUT, **kwargs)
    deadline = time.monotonic() + timeout
    too_big = f"{name} wrote more than {MAX_OUTPUT_BYTES // (1024 * 1024)} MB and was stopped."

    def oversized():
        return os.fstat(console.fileno()).st_size + _folder_size(build) > MAX_OUTPUT_BYTES

    while proc.poll() is None:
        if time.monotonic() > deadline:
            _kill_tree(proc)
            raise RuntimeError(f"{name} did not finish within {timeout} seconds.")
        if oversized():
            _kill_tree(proc)
            raise RuntimeError(too_big)
        time.sleep(_POLL_SECONDS)
    if oversized():  # it may have exited between two checks
        raise RuntimeError(too_big)
    return proc.returncode


def compile_latex(latex: str, out_dir: str = "out", engine: str = None, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Compiles a LaTeX document into a new, uniquely named PDF in out_dir. Returns its path.

    The name is unique so that concurrent compiles into the same folder never overwrite each other;
    the caller renames the file.
    """
    engine = engine or find_engine()
    os.makedirs(out_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cv-build-") as build:
        tex = os.path.join(build, "main.tex")
        with open(tex, "w", encoding="utf-8") as f:
            f.write(latex)
        for _ in range(MAX_RUNS):
            # Console output goes to an unnamed temp file, not memory, and only its tail is read back.
            with tempfile.TemporaryFile() as console:
                returncode = _run_engine(engine_command(engine, "main.tex"), build, engine_env(build, engine),
                                         console, timeout)
                output = _tail(console)
            log = _read_log(build)
            if returncode != 0 or "Rerun to get" not in log:
                break

        pdf = os.path.join(build, "main.pdf")
        if returncode != 0 or not os.path.isfile(pdf):
            detail = _errors_from_log(log) or _errors_from_log(output) or output.strip()[-1500:]
            raise RuntimeError(
                f"{engine_name(engine)} could not compile the CV (exit code {returncode}):\n{detail}"
            )

        fd, final = tempfile.mkstemp(prefix="output-", suffix=".pdf", dir=out_dir)
        with os.fdopen(fd, "wb") as dst, open(pdf, "rb") as src:
            shutil.copyfileobj(src, dst)
    return final
