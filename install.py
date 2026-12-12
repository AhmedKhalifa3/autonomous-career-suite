#!/usr/bin/env python3
"""
Autonomous Career Suite installer for macOS, Windows and Linux.

    python3 install.py              # macOS / Linux
    py -3 install.py                # Windows

Most people run the wrapper instead (install.sh or install.ps1), which finds a
Python 3.10+ for you and then runs this file.

What it does:
  1. Checks that this Python is 3.10 or newer.
  2. Fetches the 4 git submodules if they are missing.
  3. Creates a .venv in each module and installs its requirements.
  4. Creates .env and job-discovery-inbox/profile.yaml from their templates.
  5. Checks the CV backend (CV_BACKEND in .env): with "local", that a TeX engine is installed.
  6. Adds a "Career Cockpit" launcher for your OS.
  7. Prints the Claude Desktop / Cursor MCP config with the right paths.

This file only uses the standard library, and keeps its syntax old enough
that Python 3.6+ can at least print a clear "too old" message.
"""

import argparse
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys

MIN_PYTHON = (3, 10)
ROOT = os.path.dirname(os.path.abspath(__file__))
MODULES = [
    "job-discovery-inbox",
    "notion-tracker-mcp",
    "overleaf-cv-agent",
    "career-dashboard-gui",
]
SYSTEM = platform.system()  # "Darwin", "Windows", "Linux"
IS_WINDOWS = os.name == "nt"
IS_MAC = SYSTEM == "Darwin"


# ------------------------------------------------------------------ output ---

def _supports_color():
    return sys.stdout.isatty() and (not IS_WINDOWS or "WT_SESSION" in os.environ)


_COLOR = _supports_color()


def _c(code, text):
    return "\033[%sm%s\033[0m" % (code, text) if _COLOR else text


def step(msg):
    print("\n" + _c("1;34", "==> ") + _c("1", msg))


def info(msg):
    print("    " + msg)


def ok(msg):
    print("    " + _c("32", "OK ") + msg)


def warn(msg):
    print("    " + _c("33", "WARNING: ") + msg)


def fail(msg):
    print("\n" + _c("31", "ERROR: ") + msg, file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------- helpers ---

def python_install_hint():
    if IS_MAC:
        return (
            "Install a newer Python, then run ./install.sh again:\n"
            "    brew install python@3.12 python-tk@3.12\n"
            "or download the macOS installer from https://www.python.org/downloads/\n"
            "(The Python 3.9 that ships with macOS is too old for the MCP library.)"
        )
    if IS_WINDOWS:
        return (
            "Install a newer Python, then run install.ps1 again:\n"
            "    winget install Python.Python.3.12\n"
            "or download the installer from https://www.python.org/downloads/"
        )
    return (
        "Install a newer Python, then run ./install.sh again. On Ubuntu / Debian:\n"
        "    sudo apt install python3.12 python3.12-venv python3-tk\n"
        "or use your distribution's package manager, pyenv, or uv."
    )


def venv_python(module_dir, gui=False):
    if IS_WINDOWS:
        exe = "pythonw.exe" if gui else "python.exe"
        return os.path.join(module_dir, ".venv", "Scripts", exe)
    return os.path.join(module_dir, ".venv", "bin", "python")


def run(cmd, cwd=None, quiet=False):
    """Runs a command, streaming output unless quiet. Returns the exit code."""
    if quiet:
        proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if proc.returncode != 0:
            print(proc.stdout.decode("utf-8", "replace"))
        return proc.returncode
    return subprocess.call(cmd, cwd=cwd)


def python_version_of(exe):
    try:
        out = subprocess.check_output(
            [exe, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
            stderr=subprocess.DEVNULL,
        )
        major, minor = out.decode().strip().split(".")
        return int(major), int(minor)
    except Exception:
        return None


def copy_if_missing(src, dst, label):
    if os.path.exists(dst):
        info("%s already exists, left as is." % label)
        return False
    if not os.path.exists(src):
        warn("Template %s not found; skipped %s." % (os.path.relpath(src, ROOT), label))
        return False
    shutil.copyfile(src, dst)
    ok("Created %s" % label)
    return True


# ------------------------------------------------------------------ steps ---

def check_python():
    step("Checking Python")
    found = sys.version_info[:2]
    info("Using Python %d.%d at %s" % (found[0], found[1], sys.executable))
    if found < MIN_PYTHON:
        fail(
            "The Autonomous Career Suite needs Python %d.%d or newer, but this is %d.%d.\n\n%s"
            % (MIN_PYTHON + found + (python_install_hint(),))
        )
    try:
        import venv  # noqa: F401
        import ensurepip  # noqa: F401
    except ImportError:
        fail(
            "This Python has no 'venv'/'ensurepip' module.\n"
            "On Ubuntu / Debian: sudo apt install python3-venv  (or python3.X-venv)"
        )
    ok("Python %d.%d is new enough." % found)


def check_tkinter(gui_dir):
    """Checks tkinter with the GUI's own venv Python, which is what the launcher runs."""
    py = venv_python(gui_dir)
    if run([py, "-c", "import tkinter"], quiet=True) == 0:
        return True
    version = python_version_of(py) or sys.version_info[:2]
    if IS_MAC:
        hint = "brew install python-tk@%d.%d, then run the installer with --recreate" % version
    elif IS_WINDOWS:
        hint = "re-run the python.org installer and tick 'tcl/tk and IDLE'"
    else:
        hint = "sudo apt install python3-tk  (or your distribution's tkinter package)"
    warn(
        "tkinter is missing, so the Career Cockpit desktop app will not open.\n"
        "    Fix: %s\n"
        "    The scraper and MCP servers work without it." % hint
    )
    return False


def ensure_submodules(modules):
    step("Checking module folders")
    # .git is a folder in a normal clone, and a file in worktrees and --separate-git-dir clones.
    in_git = os.path.exists(os.path.join(ROOT, ".git")) and shutil.which("git")
    missing = [m for m in modules if not os.path.exists(os.path.join(ROOT, m, "requirements.txt"))]
    if missing:
        if not in_git:
            fail(
                "These module folders are empty: %s\n"
                "Clone with:  git clone --recurse-submodules "
                "https://github.com/AhmedKhalifa3/autonomous-career-suite.git" % ", ".join(missing)
            )
        info("Fetching git submodules: %s" % ", ".join(missing))
        if run(["git", "submodule", "update", "--init", "--recursive", "--"] + missing, cwd=ROOT) != 0:
            fail("git submodule update failed. Check your network connection and try again.")
        ok("Submodules fetched.")
    else:
        ok("All modules are present.")

    if in_git:
        # A '+' prefix means the checked-out commit differs from the one this repo records,
        # for example after a plain 'git pull'. Warn instead of resetting, so local work
        # inside a module is never moved.
        try:
            out = subprocess.check_output(
                ["git", "submodule", "status", "--"] + list(modules), cwd=ROOT, stderr=subprocess.DEVNULL
            ).decode("utf-8", "replace")
        except Exception:
            out = ""
        stale = [line.split()[1] for line in out.splitlines() if line.startswith("+") and len(line.split()) > 1]
        if stale:
            warn(
                "These modules are not at the version this repo expects: %s\n"
                "    To update them, run:  git submodule update --init --recursive\n"
                "    (or use 'git pull --recurse-submodules' next time), then run the installer again."
                % ", ".join(stale)
            )


def setup_module(name, recreate=False):
    module_dir = os.path.join(ROOT, name)
    step("Setting up %s" % name)
    venv_dir = os.path.join(module_dir, ".venv")
    py = venv_python(module_dir)

    if os.path.isdir(venv_dir):
        version = python_version_of(py)
        if recreate or version is None or version < MIN_PYTHON:
            reason = "--recreate was given" if recreate else (
                "it uses Python %d.%d" % version if version else "it is broken"
            )
            info("Rebuilding the existing .venv because %s." % reason)
            shutil.rmtree(venv_dir)

    if not os.path.isdir(venv_dir):
        info("Creating virtual environment (.venv)")
        if run([sys.executable, "-m", "venv", venv_dir]) != 0:
            fail("Could not create %s.\n%s" % (venv_dir, python_install_hint()))

    info("Upgrading pip")
    if run([py, "-m", "pip", "install", "--quiet", "--upgrade", "pip"], quiet=True) != 0:
        warn("pip upgrade failed; continuing with the bundled pip.")

    info("Installing requirements.txt")
    if run([py, "-m", "pip", "install", "--quiet", "-r", "requirements.txt"], cwd=module_dir) != 0:
        fail("Installing the requirements for %s failed (see the pip output above)." % name)
    ok("%s is ready." % name)


def setup_config():
    step("Creating config files")
    copy_if_missing(os.path.join(ROOT, ".env.example"), os.path.join(ROOT, ".env"), ".env")
    scout = os.path.join(ROOT, "job-discovery-inbox")
    if os.path.isdir(scout):
        copy_if_missing(
            os.path.join(scout, "profile.example.yaml"),
            os.path.join(scout, "profile.yaml"),
            "job-discovery-inbox/profile.yaml",
        )


def env_value(key, default=""):
    """A value from the suite .env, or the CV module's own .env, which takes priority."""
    value = default
    for path in (os.path.join(ROOT, ".env"), os.path.join(ROOT, "overleaf-cv-agent", ".env")):
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("export "):
                    line = line[len("export "):].lstrip()
                name, sep, rest = line.partition("=")
                if sep and name.strip() == key:
                    value = rest.split(" #")[0].strip().strip("'\"").strip()
    return os.environ.get(key) or value


_CV_BACKEND = []


def cv_backend():
    """The CV backend exactly as the CV module will see it.

    Asks the module itself (its get_backend() after its own .env loading), so .env precedence,
    variable interpolation and normalisation all match. Falls back to reading .env directly
    when the module's .venv isn't there.
    """
    if _CV_BACKEND:
        return _CV_BACKEND[0]
    d = os.path.join(ROOT, "overleaf-cv-agent")
    backend = None
    if os.path.isfile(venv_python(d)):
        try:
            out = subprocess.run(
                [venv_python(d), "-c", "import main; print(main.get_backend())"],
                cwd=d, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            if out.returncode == 0:
                backend = out.stdout.decode("utf-8", "replace").strip().splitlines()[-1]
        except (OSError, IndexError):
            backend = None
    if not backend:
        # Same normalisation as overleaf-cv-agent's get_backend().
        backend = (env_value("CV_BACKEND").strip().strip("'\"").strip() or "overleaf").lower()
    _CV_BACKEND.append(backend)
    return backend


def check_cv_backend():
    """With CV_BACKEND=local, checks for a TeX engine. Never fails the install: the CV is optional."""
    backend = cv_backend()
    step("Checking the CV backend (CV_BACKEND=%s)" % backend)
    if backend == "none":
        ok("CV generation is turned off. The CV MCP server is left out of the config below.")
        return
    if backend not in ("overleaf", "local"):
        warn("CV_BACKEND=%s is not one of overleaf, local, none. CVs won't compile until it is fixed in .env."
             % backend)
        return
    if backend != "local":
        info("CVs compile on Overleaf. Set CV_BACKEND=local in .env to compile them on this computer instead,")
        info("or CV_BACKEND=none to turn CV generation off.")
        return
    d = os.path.join(ROOT, "overleaf-cv-agent")
    try:
        proc = subprocess.run(
            [venv_python(d), "main.py", "--check"], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
    except OSError as exc:
        warn("Could not check the CV backend: %s" % exc)
        return
    lines = proc.stdout.decode("utf-8", "replace").strip().splitlines() or ["(no output)"]
    if proc.returncode == 0:
        ok(lines[-1])
        found = lines[-1].split("using ", 1)[-1].strip() if "using " in lines[-1] else ""
        if found and not os.path.isabs(env_value("TEX_ENGINE")):
            # Apps started from the Dock, Start Menu or app launcher often get a shorter PATH than this shell.
            info("Claude Desktop and Cursor may not see this shell's PATH. To be safe, add this line to .env:")
            info("    TEX_ENGINE=%s" % found)
        return
    text = "\n".join(lines)
    missing = "Install a TeX engine" in text or "none was found" in text or "no such program" in text
    if missing:
        warn("No TeX engine yet, so CVs can't be compiled. The rest of the suite works without one.")
        shown = lines[1:] if len(lines) > 1 else lines
    else:
        # The engine exists, but it cannot be stopped from reading files outside the build folder
        # (TeX Live 2026 on Windows). The check's own message says what to install instead.
        warn("Local CV compiles are not safe with this TeX engine. The rest of the suite works without them.")
        shown = lines
    for line in shown:
        info(line)


def ensure_icon(gui_dir):
    """Returns the path of assets/icon.png, generating it with Pillow if needed."""
    icon = os.path.join(gui_dir, "assets", "icon.png")
    if os.path.exists(icon):
        return icon
    script = (
        "from PIL import Image, ImageDraw\n"
        "import os, sys\n"
        "img = Image.new('RGBA', (256, 256), (0, 0, 0, 0))\n"
        "d = ImageDraw.Draw(img)\n"
        "d.rounded_rectangle([16, 16, 240, 240], radius=48, fill='#1e1e28', outline='#3498db', width=4)\n"
        "d.rounded_rectangle([52, 90, 204, 196], radius=20, fill='#2c3e50', outline='#ecf0f1', width=3)\n"
        "d.rounded_rectangle([96, 60, 160, 96], radius=14, outline='#ecf0f1', width=6)\n"
        "d.rectangle([52, 134, 204, 142], fill='#3498db')\n"
        "os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)\n"
        "img.save(sys.argv[1])\n"
    )
    run([venv_python(gui_dir), "-c", script, icon], quiet=True)
    return icon if os.path.exists(icon) else None


def install_launcher_linux(gui_dir):
    script = os.path.join(gui_dir, "install_desktop_app.sh")
    if not os.path.exists(script) or not shutil.which("bash"):
        warn("Skipped the app-menu entry (install_desktop_app.sh or bash not found).")
        return
    if run(["bash", script], cwd=gui_dir) == 0:
        ok("Added Career Cockpit to your applications menu.")
    else:
        warn("Could not add the app-menu entry. You can still run career-dashboard-gui/run.sh.")


def install_launcher_mac(gui_dir):
    apps_dir = os.path.expanduser("~/Applications")
    app = os.path.join(apps_dir, "Career Cockpit.app")
    macos_dir = os.path.join(app, "Contents", "MacOS")
    res_dir = os.path.join(app, "Contents", "Resources")
    if os.path.isdir(app):
        shutil.rmtree(app)
    os.makedirs(macos_dir)
    os.makedirs(res_dir)

    launcher = os.path.join(macos_dir, "career-cockpit")
    with open(launcher, "w", encoding="utf-8") as f:
        f.write(
            "#!/bin/bash\n"
            "# Generated by autonomous-career-suite/install.py\n"
            "cd %s || exit 1\n"
            'exec %s app.py "$@"\n' % (shlex.quote(gui_dir), shlex.quote(venv_python(gui_dir)))
        )
    os.chmod(launcher, 0o755)

    icon_line = ""
    icon = ensure_icon(gui_dir)
    if icon and shutil.which("sips"):
        icns = os.path.join(res_dir, "icon.icns")
        if run(["sips", "-s", "format", "icns", icon, "--out", icns], quiet=True) == 0:
            icon_line = "  <key>CFBundleIconFile</key><string>icon</string>\n"

    with open(os.path.join(app, "Contents", "Info.plist"), "w", encoding="utf-8") as f:
        f.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n<dict>\n'
            "  <key>CFBundleName</key><string>Career Cockpit</string>\n"
            "  <key>CFBundleDisplayName</key><string>Career Cockpit</string>\n"
            "  <key>CFBundleIdentifier</key><string>io.github.ahmedkhalifa3.career-cockpit</string>\n"
            "  <key>CFBundleExecutable</key><string>career-cockpit</string>\n"
            "  <key>CFBundlePackageType</key><string>APPL</string>\n"
            "  <key>CFBundleShortVersionString</key><string>1.0</string>\n"
            "  <key>NSHighResolutionCapable</key><true/>\n"
            + icon_line
            + "</dict>\n</plist>\n"
        )
    ok("Created %s (find it in Launchpad or Spotlight)." % app)


def install_launcher_windows(gui_dir):
    appdata = os.environ.get("APPDATA")
    if not appdata or not shutil.which("powershell"):
        warn("Skipped the Start Menu shortcut. You can still double-click career-dashboard-gui\\run.bat.")
        return
    programs = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs")
    os.makedirs(programs, exist_ok=True)
    shortcut = os.path.join(programs, "Career Cockpit.lnk")

    icon_arg = ""
    png = ensure_icon(gui_dir)
    if png:
        ico = os.path.join(gui_dir, "assets", "icon.ico")
        conv = "from PIL import Image; import sys; Image.open(sys.argv[1]).save(sys.argv[2], sizes=[(256, 256), (64, 64), (32, 32), (16, 16)])"
        if run([venv_python(gui_dir), "-c", conv, png, ico], quiet=True) == 0:
            icon_arg = ico

    def ps_quote(value):
        return "'" + value.replace("'", "''") + "'"

    ps = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(%s);"
        "$s.TargetPath = %s;"
        "$s.Arguments = '\"app.py\"';"
        "$s.WorkingDirectory = %s;"
        "$s.Description = 'Career Cockpit - job search dashboard';"
        "%s"
        "$s.Save()"
        % (
            ps_quote(shortcut),
            ps_quote(venv_python(gui_dir, gui=True)),
            ps_quote(gui_dir),
            ("$s.IconLocation = %s;" % ps_quote(icon_arg)) if icon_arg else "",
        )
    )
    if run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], quiet=True) == 0:
        ok("Added Career Cockpit to the Start Menu.")
    else:
        warn("Could not create the Start Menu shortcut. You can still double-click career-dashboard-gui\\run.bat.")


def install_launcher(has_tk):
    gui_dir = os.path.join(ROOT, "career-dashboard-gui")
    if not os.path.isdir(os.path.join(gui_dir, ".venv")):
        return
    step("Adding the Career Cockpit launcher")
    if not has_tk:
        warn("Skipped, because tkinter is missing (see the warning above).")
        return
    try:
        if IS_MAC:
            install_launcher_mac(gui_dir)
        elif IS_WINDOWS:
            install_launcher_windows(gui_dir)
        else:
            install_launcher_linux(gui_dir)
    except Exception as exc:  # A launcher is a convenience; never fail the install for it.
        warn("Could not create the launcher: %s" % exc)


def claude_config_path():
    if IS_MAC:
        return "~/Library/Application Support/Claude/claude_desktop_config.json"
    if IS_WINDOWS:
        return "%APPDATA%\\Claude\\claude_desktop_config.json"
    return "~/.config/Claude/claude_desktop_config.json"


def print_next_steps(modules):
    servers = {}
    if "notion-tracker-mcp" in modules:
        d = os.path.join(ROOT, "notion-tracker-mcp")
        servers["notion-job-tracker"] = {"command": venv_python(d), "args": [os.path.join(d, "server.py")]}
    if "overleaf-cv-agent" in modules and cv_backend() != "none":
        d = os.path.join(ROOT, "overleaf-cv-agent")
        servers["overleaf-cv"] = {"command": venv_python(d), "args": [os.path.join(d, "server.py")]}
        # Settings given to the installer's shell rather than .env must reach the MCP server too.
        overrides = dict((k, os.environ[k]) for k in ("CV_BACKEND", "TEX_ENGINE") if k in os.environ)
        if overrides:
            servers["overleaf-cv"]["env"] = overrides

    if IS_MAC:
        launch = "open Career Cockpit from Launchpad or Spotlight, or run ./career-dashboard-gui/run.sh"
    elif IS_WINDOWS:
        launch = "open Career Cockpit from the Start Menu, or double-click career-dashboard-gui\\run.bat"
    else:
        launch = "open Career Cockpit from your app menu, or run ./career-dashboard-gui/run.sh"

    step("Done! Next steps")
    print(
        "\n  1. Put your Notion credentials (and Overleaf's, if CV_BACKEND=overleaf) in:\n"
        "       %s\n"
        "  2. Edit your search criteria in:\n"
        "       %s\n"
        "  3. Launch the desktop app: %s\n"
        % (
            os.path.join(ROOT, ".env"),
            os.path.join(ROOT, "job-discovery-inbox", "profile.yaml"),
            launch,
        )
    )
    if servers:
        print(
            "  4. To use the MCP servers in Claude Desktop, add this to\n"
            "     %s (Cursor: ~/.cursor/mcp.json):\n" % claude_config_path()
        )
        print("\n".join("     " + line for line in json.dumps({"mcpServers": servers}, indent=2).splitlines()))
        print()


def base_python():
    """The interpreter a venv was built from, or None when it can't be found."""
    if IS_WINDOWS:
        candidates = [os.path.join(sys.base_prefix, "python.exe")]
    else:
        v = "%d.%d" % sys.version_info[:2]
        candidates = [os.path.join(sys.base_prefix, "bin", n) for n in ("python" + v, "python3", "python")]
    candidates.append(getattr(sys, "_base_executable", None))
    for exe in candidates:
        # Must be the same Python version, and not the venv's own interpreter.
        if (
            exe
            and os.path.isfile(exe)
            and os.path.realpath(os.path.dirname(exe)) != os.path.realpath(os.path.dirname(sys.executable))
            and python_version_of(exe) == tuple(sys.version_info[:2])
        ):
            return exe
    return None


def leave_active_venv():
    """Re-runs the installer outside any active virtualenv.

    The installer creates, and with --recreate deletes, the modules' .venv folders, so it must
    not run from one of them: deleting the interpreter in use would break the run.
    """
    if sys.prefix == sys.base_prefix or os.environ.get("_CAREER_SUITE_REEXEC"):
        return
    exe = base_python()
    if not exe:
        fail("Please deactivate your virtual environment (run 'deactivate') and run the installer again.")
    env = dict(os.environ, _CAREER_SUITE_REEXEC="1")
    env.pop("VIRTUAL_ENV", None)
    sys.exit(subprocess.call([exe, os.path.abspath(__file__)] + sys.argv[1:], env=env))


# ------------------------------------------------------------------- main ---

def main():
    parser = argparse.ArgumentParser(description="Install the Autonomous Career Suite.")
    parser.add_argument(
        "--only", nargs="+", choices=MODULES, metavar="MODULE",
        help="Set up only these modules (default: all). Choices: %s" % ", ".join(MODULES),
    )
    parser.add_argument("--no-launcher", action="store_true", help="Do not add a desktop / Start Menu launcher.")
    parser.add_argument("--recreate", action="store_true", help="Delete and rebuild every module's .venv.")
    args = parser.parse_args()
    leave_active_venv()

    print(_c("1", "Autonomous Career Suite installer") + " (%s %s)" % (SYSTEM, platform.machine()))
    check_python()
    modules = args.only or MODULES
    ensure_submodules(modules)
    for name in modules:
        setup_module(name, recreate=args.recreate)

    has_tk = False
    if "career-dashboard-gui" in modules:
        step("Checking tkinter for the desktop app")
        has_tk = check_tkinter(os.path.join(ROOT, "career-dashboard-gui"))
        if has_tk:
            ok("tkinter is available.")

    setup_config()
    if "overleaf-cv-agent" in modules:
        check_cv_backend()
    if not args.no_launcher and "career-dashboard-gui" in modules:
        install_launcher(has_tk)
    print_next_steps(modules)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(130)
