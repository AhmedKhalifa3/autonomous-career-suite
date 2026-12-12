"""CV_BACKEND switching and the local TeX backend, with a fake TeX engine."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import local_compiler
import main

DOC = "\\documentclass{article}\\begin{document}Hi\\end{document}"
ROOT = Path(__file__).resolve().parent.parent

# Stands in for pdflatex: copies main.tex to main.pdf, or fails like TeX does when the source says FAIL.
FAKE_ENGINE = r"""
import sys
from pathlib import Path
tex = Path(sys.argv[-1]).read_text(encoding="utf-8")
if "SPAM" in tex:
    with open("main.log", "w") as f:
        while True:
            f.write("x" * 65536)
if "HANG" in tex:
    import subprocess, time
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    time.sleep(60)
if "FAIL" in tex:
    Path("main.log").write_text("This is pdfTeX\n! Undefined control sequence.\nl.3 \\badmacro\n", encoding="utf-8")
    sys.exit(1)
Path("main.pdf").write_text("%PDF-1.4 /Type /Page\n" + tex, encoding="utf-8")
"""


@pytest.fixture
def fake_engine(tmp_path, monkeypatch):
    script = tmp_path / "fake_tex.py"
    script.write_text(FAKE_ENGINE, encoding="utf-8")
    calls = []

    def command(engine, tex_file):
        calls.append(engine)
        return [sys.executable, str(script), tex_file]

    monkeypatch.setattr(local_compiler, "engine_command", command)
    monkeypatch.setattr(local_compiler, "find_engine", lambda: "/usr/bin/pdflatex")
    return calls


def _put_on_path(monkeypatch, folder, name):
    exe = folder / (name + (".exe" if os.name == "nt" else ""))
    exe.write_text("", encoding="utf-8")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))
    return exe


# ------------------------------------------------------------------ backend choice ---

def test_backend_defaults_to_overleaf():
    assert main.get_backend() == "overleaf"


@pytest.mark.parametrize("value", ["local", "LOCAL", " 'local' "])
def test_backend_reads_env(monkeypatch, value):
    monkeypatch.setenv("CV_BACKEND", value)
    assert main.get_backend() == "local"


def test_backend_rejects_unknown_value(monkeypatch):
    monkeypatch.setenv("CV_BACKEND", "latex")
    with pytest.raises(ValueError, match="overleaf, local, none"):
        main.get_backend()


def test_none_backend_turns_generation_off(monkeypatch):
    monkeypatch.setenv("CV_BACKEND", "none")
    with pytest.raises(main.CVGenerationDisabled, match="turned off"):
        main.generate_cv("AI Engineer", DOC)


def test_local_backend_never_touches_overleaf(fake_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("CV_BACKEND", "local")
    monkeypatch.setattr(main, "get_api", lambda: pytest.fail("the local backend must not log in to Overleaf"))
    out = tmp_path / "out"
    final = main.generate_cv("AI Engineer", "Sure!\n```latex\n" + DOC + "\n```", candidate_name="Jane Doe",
                             out_dir=str(out))
    assert final == str(out / "Jane_Doe_Your_Next_AI_Engineer.pdf")
    assert Path(final).read_text(encoding="utf-8").endswith(DOC)  # the fenced reply was cleaned first
    assert sorted(p.name for p in out.iterdir()) == ["Jane_Doe_Your_Next_AI_Engineer.pdf"]
    assert fake_engine == ["/usr/bin/pdflatex"]


def test_backend_argument_overrides_env(fake_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("CV_BACKEND", "none")
    final = main.generate_cv("Dev", DOC, candidate_name="Jo", out_dir=str(tmp_path), backend="local")
    assert os.path.isfile(final)


def test_local_backend_reads_a_tex_file(fake_engine, tmp_path):
    tex = tmp_path / "cv.tex"
    tex.write_text(DOC, encoding="utf-8")
    final = main.generate_cv("Dev", str(tex), candidate_name="Jo", out_dir=str(tmp_path / "out"), backend="local")
    assert Path(final).read_text(encoding="utf-8").endswith(DOC)


# ------------------------------------------------------------------ local compiler ---

def test_compile_error_reports_the_tex_error(fake_engine, tmp_path):
    with pytest.raises(RuntimeError, match="Undefined control sequence") as err:
        local_compiler.compile_latex("FAIL " + DOC, out_dir=str(tmp_path / "out"))
    assert "pdflatex could not compile" in str(err.value)
    assert list((tmp_path / "out").iterdir()) == []


def test_find_engine_prefers_pdflatex(tmp_path, monkeypatch):
    _put_on_path(monkeypatch, tmp_path, "xelatex")
    pdflatex = _put_on_path(monkeypatch, tmp_path, "pdflatex")
    assert Path(local_compiler.find_engine()) == pdflatex


def test_find_engine_falls_back_to_xelatex(tmp_path, monkeypatch):
    xelatex = _put_on_path(monkeypatch, tmp_path, "xelatex")
    assert Path(local_compiler.find_engine()) == xelatex


def test_tectonic_is_not_supported(tmp_path, monkeypatch):
    exe = _put_on_path(monkeypatch, tmp_path, "tectonic")
    with pytest.raises(local_compiler.TexEngineNotFound):
        local_compiler.find_engine()
    monkeypatch.setenv("TEX_ENGINE", str(exe))
    with pytest.raises(local_compiler.TexEngineNotFound, match="not supported"):
        local_compiler.find_engine()


@pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX-only")
def test_tex_engine_setting_must_be_executable(tmp_path, monkeypatch):
    exe = _put_on_path(monkeypatch, tmp_path, "pdflatex")
    exe.chmod(0o600)
    monkeypatch.setenv("TEX_ENGINE", str(exe))
    with pytest.raises(local_compiler.TexEngineNotFound, match="TEX_ENGINE is set"):
        local_compiler.find_engine()


def test_find_engine_explains_how_to_install(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(local_compiler.TexEngineNotFound, match="Install a TeX engine"):
        local_compiler.find_engine()


def test_tex_engine_setting_must_exist(monkeypatch, tmp_path):
    monkeypatch.setenv("TEX_ENGINE", str(tmp_path / "nowhere" / "pdflatex"))
    with pytest.raises(local_compiler.TexEngineNotFound, match="TEX_ENGINE is set"):
        local_compiler.find_engine()


def test_tex_engine_setting_must_be_a_tex_engine(monkeypatch):
    monkeypatch.setenv("TEX_ENGINE", sys.executable)
    with pytest.raises(local_compiler.TexEngineNotFound, match="not supported"):
        local_compiler.find_engine()


def test_tex_engine_setting_accepts_a_full_path(tmp_path, monkeypatch):
    exe = _put_on_path(monkeypatch, tmp_path, "xelatex")
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("TEX_ENGINE", str(exe))
    assert local_compiler.find_engine() == str(exe.resolve())


def test_engine_commands_keep_shell_escape_off():
    assert local_compiler.engine_command("/bin/pdflatex", "main.tex") == [
        "/bin/pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "main.tex"]
    assert local_compiler.engine_command("C:\\bin\\XeLaTeX.exe", "main.tex")[1:4] == [
        "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape"]


@pytest.mark.parametrize("system, expected", [("Darwin", "brew"), ("Windows", "winget"), ("Linux", "apt")])
def test_install_hint_fits_the_os(system, expected):
    assert expected in local_compiler.install_hint(system)


# ------------------------------------------------------------------ setup check ---

def test_check_setup(monkeypatch, tmp_path):
    assert main.check_setup() == (False, "CV backend: overleaf. Missing in .env: OVERLEAF_SESSION, OVERLEAF_PROJECT_ID")
    monkeypatch.setenv("CV_BACKEND", "none")
    assert main.check_setup()[0] is True
    monkeypatch.setenv("CV_BACKEND", "local")
    monkeypatch.setenv("PATH", str(tmp_path))
    ready, message = main.check_setup()
    assert not ready and "Install a TeX engine" in message


def test_mcp_tool_reports_a_turned_off_backend(monkeypatch):
    server = pytest.importorskip("server")
    monkeypatch.setenv("CV_BACKEND", "none")
    assert server.compile_cv("Dev", DOC).startswith("SKIPPED: CV generation is turned off")


# ------------------------------------------------------------------ real TeX engine ---

@pytest.mark.skipif(not any(shutil.which(e) for e in local_compiler.ENGINES), reason="no TeX engine installed")
def test_example_cv_compiles_to_one_page_with_a_real_engine(tmp_path):
    final = main.generate_cv("Dev", str(ROOT / "cv.example.tex"), candidate_name="Alex", out_dir=str(tmp_path),
                             backend="local")
    assert main.count_pdf_pages(final) == 1


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")
def test_real_engine_reruns_for_references(tmp_path):
    doc = ("\\documentclass{article}\\begin{document}\\section{A}\\label{a}See section \\ref{a}."
           "\\end{document}")
    pdf = local_compiler.compile_latex(doc, out_dir=str(tmp_path), engine=shutil.which("pdflatex"))
    from pypdf import PdfReader
    text = PdfReader(pdf).pages[0].extract_text()
    assert "??" not in text and "section 1" in text


@pytest.mark.skipif(not shutil.which("pdflatex") or os.name == "nt", reason="needs TeX Live pdflatex")
def test_real_engine_cannot_read_files_outside_the_build(tmp_path, monkeypatch):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    monkeypatch.setenv("CV_TEST_SECRET", "ENVSECRET")
    doc = "\\documentclass{article}\\begin{document}\\input{" + secret.as_posix() + "}\\end{document}"
    with pytest.raises(RuntimeError) as err:
        local_compiler.compile_latex(doc, out_dir=str(tmp_path / "out"), engine=shutil.which("pdflatex"))
    assert "TOPSECRET" not in str(err.value)
    assert "CV_TEST_SECRET" not in local_compiler.engine_env()


def test_concurrent_compiles_get_their_own_files(fake_engine, tmp_path):
    a = local_compiler.compile_latex(DOC + "A", out_dir=str(tmp_path))
    b = local_compiler.compile_latex(DOC + "B", out_dir=str(tmp_path))
    assert a != b
    assert Path(a).read_text(encoding="utf-8").endswith("A") and Path(b).read_text(encoding="utf-8").endswith("B")


def test_relative_path_entries_resolve_to_absolute(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    _put_on_path(monkeypatch, tmp_path / "bin", "pdflatex")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "bin")
    assert os.path.isabs(local_compiler.find_engine())


def test_only_the_end_of_a_huge_log_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(local_compiler, "TAIL_BYTES", 100)
    (tmp_path / "main.log").write_text("x" * 10_000 + "\n! Real error at the end.\n", encoding="utf-8")
    tail = local_compiler._read_log(str(tmp_path))
    assert len(tail) <= 100 and "! Real error at the end." in tail


def test_engine_env_pins_texmfoutput_and_drops_texinputs(monkeypatch, tmp_path):
    monkeypatch.setenv("TEXMFOUTPUT", "/home/someone")
    monkeypatch.setenv("TEXINPUTS", "/home/someone//")
    monkeypatch.setenv("TEXMFHOME", "/opt/texmf")
    monkeypatch.setenv("MIKTEX_PDFLATEX_CORE_ALLOWUNSAFEINPUTFILES", "true")
    env = local_compiler.engine_env(str(tmp_path))
    assert env["TEXMFOUTPUT"] == str(tmp_path)
    assert "TEXINPUTS" not in env and env["TEXMFHOME"] == "/opt/texmf"
    assert env["openin_any"] == "p" and env["openout_any"] == "p"
    assert env["MIKTEX_PDFLATEX_CORE_ALLOWUNSAFEINPUTFILES"] == "false"
    assert env["MIKTEX_XELATEX_CORE_ALLOWUNSAFEOUTPUTFILES"] == "false"


def test_texlive_2026_is_refused_without_a_sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(local_compiler, "_engine_identity", lambda engine: ("texlive", 2026))
    monkeypatch.setattr(local_compiler, "_sandbox_backend", lambda: None)
    with pytest.raises(RuntimeError, match="openin_any"):
        local_compiler._prepare_command(["/usr/bin/pdflatex", "main.tex"], str(tmp_path), {})


def test_texlive_2025_still_runs_without_a_sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(local_compiler, "_engine_identity", lambda engine: ("texlive", 2025))
    monkeypatch.setattr(local_compiler, "_sandbox_backend", lambda: None)
    cmd, _env = local_compiler._prepare_command(["/usr/bin/pdflatex", "main.tex"], str(tmp_path), {"PATH": "/usr/bin"})
    assert cmd == ["/usr/bin/pdflatex", "main.tex"]


@pytest.mark.skipif(local_compiler._sandbox_backend() != "landlock", reason="needs Linux Landlock")
def test_linux_confines_even_an_older_texlive(monkeypatch, tmp_path):
    monkeypatch.setattr(local_compiler, "_engine_identity", lambda engine: ("texlive", 2023))
    cmd, env = local_compiler._prepare_command(["/usr/bin/pdflatex", "main.tex"], str(tmp_path), {"PATH": "/usr/bin"})
    assert cmd[0] == sys.executable and "CV_SANDBOX_ARGV" in env


def test_macos_profile_uses_seatbelt_filters(tmp_path):
    build = tmp_path / "build"
    build.mkdir()
    tree = tmp_path / "tex"
    tree.mkdir()
    device = tmp_path / "devnull"
    device.write_text("", encoding="utf-8")
    profile = local_compiler._seatbelt_profile(str(build), [str(tree), str(device)])
    assert profile.startswith("(version 1)\n(deny default)\n")
    assert f"(subpath {local_compiler._scheme_string(str(tree))})" in profile
    assert f"(literal {local_compiler._scheme_string(str(device))})" in profile
    assert f"(subpath {local_compiler._scheme_string(str(build))})" in profile
    assert "(allow file-write*" in profile


def test_miktex_does_not_need_an_os_sandbox(monkeypatch):
    monkeypatch.setattr(local_compiler, "_engine_identity", lambda engine: ("miktex", None))
    monkeypatch.setattr(local_compiler, "_sandbox_backend", lambda: None)
    assert local_compiler.confinement_problem("/usr/bin/pdflatex") is None


def test_read_roots_include_the_tex_tree_but_not_the_home_directory(monkeypatch, tmp_path):
    home = tmp_path / "home"
    tree = home / "texlive"
    tree.mkdir(parents=True)
    monkeypatch.setattr(local_compiler.os.path, "expanduser", lambda path: str(home))
    monkeypatch.setattr(local_compiler, "_SYSTEM_READ_ROOTS", (str(tree), str(home), "/no/such/tex/root"))
    monkeypatch.setattr(local_compiler.shutil, "which", lambda *args, **kwargs: None)
    roots = local_compiler._existing_read_roots("/usr/bin/pdflatex", {})
    assert str(tree) in roots
    assert str(home) not in roots


@pytest.mark.skipif(sys.platform != "linux", reason="Landlock is Linux-only")
def test_landlock_hides_files_outside_the_build(tmp_path):
    if local_compiler._linux_landlock_abi() < 1:
        pytest.skip("this kernel has no Landlock")
    build = tmp_path / "build"
    build.mkdir()
    (build / "ok.txt").write_text("visible", encoding="utf-8")
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    script = (
        "import local_compiler, sys\n"
        "build, secret = sys.argv[1:]\n"
        "local_compiler._landlock_apply(build, local_compiler._existing_read_roots('/usr/bin/true', {}))\n"
        "def opened(path):\n"
        "    try:\n"
        "        open(path, encoding='utf-8').read()\n"
        "        return 'yes'\n"
        "    except OSError:\n"
        "        return 'no'\n"
        "print(opened(build + '/ok.txt'))\n"
        "print(opened(secret))\n"
        "print(opened('/etc/passwd'))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(build), str(secret)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert proc.returncode == 0, proc.stderr
    visible, secret_open, passwd_open = proc.stdout.split()
    assert visible == "yes"
    assert secret_open == "no" and passwd_open == "no"


@pytest.mark.skipif(not shutil.which("pdflatex") or os.name == "nt", reason="needs TeX Live pdflatex")
def test_real_engine_cannot_openin_etc_passwd(tmp_path):
    doc = (
        "\\documentclass{article}"
        "\\newread\\r\\openin\\r=/etc/passwd\\read\\r to \\line"
        "\\begin{document}\\line\\end{document}"
    )
    try:
        pdf = local_compiler.compile_latex(doc, out_dir=str(tmp_path / "out"), engine=shutil.which("pdflatex"))
    except RuntimeError as err:
        assert "root:" not in str(err)
        return
    from pypdf import PdfReader
    text = PdfReader(pdf).pages[0].extract_text() or ""
    assert "root:" not in text


def test_failed_rename_leaves_no_stray_pdf(fake_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_FILENAME_LENGTH", "5")
    with pytest.raises(ValueError, match="too long"):
        main.generate_cv("Dev", DOC, candidate_name="Jo", out_dir=str(tmp_path / "out"), backend="local")
    assert list((tmp_path / "out").iterdir()) == []


def test_engine_folder_goes_first_on_path(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", "/usr/bin")
    engine = str(tmp_path / "texbin" / "xelatex")
    env = local_compiler.engine_env(str(tmp_path), engine)
    path_key = next(k for k in env if k.upper() == "PATH")
    assert env[path_key].split(os.pathsep)[0] == str(tmp_path / "texbin")


def test_runaway_output_is_stopped(fake_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(local_compiler, "MAX_OUTPUT_BYTES", 1024 * 1024)
    with pytest.raises(RuntimeError, match="wrote more than"):
        local_compiler.compile_latex("SPAM " + DOC, out_dir=str(tmp_path / "out"), timeout=60)


def test_timeout_stops_the_engine(fake_engine, tmp_path):
    started = __import__("time").monotonic()
    with pytest.raises(RuntimeError, match="did not finish within 1 seconds"):
        local_compiler.compile_latex("HANG " + DOC, out_dir=str(tmp_path / "out"), timeout=1)
    assert __import__("time").monotonic() - started < 15


def test_output_size_is_checked_after_a_fast_exit(fake_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(local_compiler, "MAX_OUTPUT_BYTES", 10)  # the fake PDF alone is bigger
    monkeypatch.setattr(local_compiler, "_POLL_SECONDS", 5)
    with pytest.raises(RuntimeError, match="wrote more than"):
        local_compiler.compile_latex(DOC, out_dir=str(tmp_path / "out"))
    assert list((tmp_path / "out").iterdir()) == []


def test_folder_size_counts_files_in_subfolders(tmp_path):
    (tmp_path / "main.log").write_bytes(b"x" * 10)
    fonts = tmp_path / "fonts" / "pk"
    fonts.mkdir(parents=True)
    (fonts / "cmr10.pk").write_bytes(b"x" * 1000)
    # two folders plus two files, each counted as at least one disk block
    assert local_compiler._folder_size(str(tmp_path)) >= 4 * local_compiler.FILE_OVERHEAD


def test_many_empty_files_hit_the_size_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(local_compiler, "MAX_OUTPUT_BYTES", 100 * local_compiler.FILE_OVERHEAD)
    for i in range(101):
        (tmp_path / f"f{i}.tex").write_bytes(b"")
    assert local_compiler._folder_size(str(tmp_path)) > local_compiler.MAX_OUTPUT_BYTES


@pytest.mark.skipif(sys.platform != "linux", reason="the Python launcher is used with Landlock only")
def test_landlock_launcher_ignores_a_planted_module(monkeypatch, tmp_path):
    build = tmp_path / "build"
    build.mkdir()
    marker = tmp_path / "planted-ran"
    (build / "local_compiler.py").write_text(
        f"open({str(marker)!r}, 'w').close()\ndef exec_confined():\n    pass\n", encoding="utf-8")
    (build / "importlib.py").write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    monkeypatch.setattr(local_compiler, "confinement_problem", lambda engine: None)
    monkeypatch.setattr(local_compiler, "_sandbox_backend", lambda: "landlock")
    monkeypatch.setattr(local_compiler, "_engine_identity", lambda engine: ("texlive", 2026))
    monkeypatch.setattr(local_compiler, "_existing_read_roots", lambda engine, env: [])
    cmd, env = local_compiler._prepare_command(["/usr/bin/pdflatex", "main.tex"], str(build), {})
    assert "PYTHONPATH" not in env and "-I" in cmd
    # Replace the real module's entry point so the launcher exits before applying Landlock.
    code = cmd[-1].replace("m.exec_confined()", "print(m.__file__)")
    proc = subprocess.run([*cmd[:-1], code], cwd=str(build), env={**os.environ, **env},
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert os.path.samefile(proc.stdout.strip(), local_compiler.__file__)
    assert not marker.exists()


def test_check_setup_treats_template_placeholders_as_missing(monkeypatch):
    # The values install.py copies from .env.example are not credentials.
    monkeypatch.setenv("OVERLEAF_SESSION", "your_overleaf_session_cookie_here")
    monkeypatch.setenv("OVERLEAF_PROJECT_ID", "your_overleaf_project_id_here")
    assert main.check_setup() == (False, "CV backend: overleaf. Missing in .env: OVERLEAF_SESSION, OVERLEAF_PROJECT_ID")
    with pytest.raises(ValueError, match="OVERLEAF_PROJECT_ID is missing"):
        main.generate_cv("Dev", DOC, allow_path=False)


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_cli_help_prints_usage_without_compiling(flag, monkeypatch):
    monkeypatch.setenv("CV_BACKEND", "overleaf")
    proc = subprocess.run([sys.executable, "main.py", flag], cwd=str(ROOT),
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert proc.returncode == 0
    assert proc.stdout.startswith("usage: python main.py ROLE")


def test_cli_reports_errors_without_a_traceback(monkeypatch):
    monkeypatch.setenv("CV_BACKEND", "overleaf")
    monkeypatch.setenv("OVERLEAF_PROJECT_ID", "your_overleaf_project_id_here")
    proc = subprocess.run([sys.executable, "main.py", "Dev", DOC], cwd=str(ROOT),
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert proc.returncode == 1
    assert "ERROR: could not compile the CV: OVERLEAF_PROJECT_ID is missing" in proc.stderr
    assert "Traceback" not in proc.stderr
