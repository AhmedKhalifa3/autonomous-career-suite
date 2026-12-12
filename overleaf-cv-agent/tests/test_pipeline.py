"""Upload, compile, download and rename, with the Overleaf API and HTTP mocked."""

import types
from unittest.mock import MagicMock

import pytest

import main

DOC = "\\documentclass{article}\\begin{document}Hi\\end{document}"


@pytest.fixture
def api():
    fake = MagicMock()
    fake.project_get_files.return_value = types.SimpleNamespace(id="root-folder")
    fake._get_csrf_token.return_value = "csrf-1"
    session = fake._get_session.return_value
    session.post.return_value.json.return_value = {
        "status": "success",
        "outputFiles": [{"path": "output.log", "url": "/log"}, {"path": "output.pdf", "url": "/build/output.pdf"}],
        "pdfDownloadDomain": "https://pdf.test",
        "compileGroup": "priority",
        "clsiServerId": "clsi-7",
    }
    return fake


@pytest.fixture
def pdf_download(monkeypatch):
    calls = []

    def fake_get(url, params=None):
        calls.append((url, params))
        res = MagicMock()
        res.content = b"%PDF-1.4 /Type /Page /Type /Page"
        return res

    monkeypatch.setattr(main.requests, "get", fake_get)
    return calls


def test_upload_tex_sends_clean_latex(api):
    main.upload_tex("proj-1", "Here you go:\n```latex\n" + DOC + "\n```", api=api)
    api.project_upload_file.assert_called_once_with("proj-1", "root-folder", "main.tex", DOC.encode("utf-8"))


def test_upload_tex_reads_a_file_path(api, tmp_path):
    tex = tmp_path / "cv.tex"
    tex.write_text(DOC, encoding="utf-8")
    main.upload_tex("proj-1", str(tex), api=api)
    assert api.project_upload_file.call_args.args[3] == DOC.encode("utf-8")


def test_upload_tex_never_opens_a_path_when_paths_are_off(api, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOKEN=abc", encoding="utf-8")
    main.upload_tex("proj-1", str(secret), api=api, allow_path=False)
    assert api.project_upload_file.call_args.args[3] == str(secret).encode("utf-8")


def test_mcp_tool_treats_its_argument_as_text(api, pdf_download, tmp_path, monkeypatch):
    import server

    secret = tmp_path / "secret.txt"
    secret.write_text("TOKEN=abc", encoding="utf-8")
    monkeypatch.setattr(main, "get_api", lambda: api)
    monkeypatch.setenv("OVERLEAF_PROJECT_ID", "proj-1")
    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    server.compile_cv("AI Engineer", str(secret))
    uploaded = api.project_upload_file.call_args.args[3]
    assert b"TOKEN" not in uploaded and uploaded == str(secret).encode("utf-8")


def test_compile_project_posts_with_csrf(api):
    res = main.compile_project("proj-1", api=api)
    url = api._get_session.return_value.post.call_args.args[0]
    headers = api._get_session.return_value.post.call_args.kwargs["headers"]
    assert url == "https://www.overleaf.com/project/proj-1/compile?enable_pdf_caching=true"
    assert headers["x-csrf-token"] == "csrf-1"
    assert res["status"] == "success"


def test_download_pdf_picks_the_pdf_output(api, pdf_download, tmp_path):
    res = api._get_session.return_value.post.return_value.json.return_value
    path = main.download_pdf(res, out_dir=str(tmp_path))
    url, params = pdf_download[0]
    assert url == "https://pdf.test/build/output.pdf"
    assert params["compileGroup"] == "priority" and params["clsiserverid"] == "clsi-7"
    assert (tmp_path / "output.pdf").read_bytes().startswith(b"%PDF")
    assert path == str(tmp_path / "output.pdf")


def test_generate_cv_end_to_end(api, pdf_download, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "get_api", lambda: api)
    monkeypatch.setenv("OVERLEAF_PROJECT_ID", "proj-1")
    final = main.generate_cv("AI Engineer", DOC, candidate_name="Jane Doe", out_dir=str(tmp_path))
    assert final == str(tmp_path / "Jane_Doe_Your_Next_AI_Engineer.pdf")
    assert main.count_pdf_pages(final) == 2  # pypdf can't read the stub, so the fallback counts pages


def test_generate_cv_needs_project_id():
    with pytest.raises(ValueError, match="OVERLEAF_PROJECT_ID"):
        main.generate_cv("AI Engineer", DOC)


def test_generate_cv_reports_failed_compile(api, monkeypatch):
    api._get_session.return_value.post.return_value.json.return_value = {"status": "failure"}
    monkeypatch.setattr(main, "get_api", lambda: api)
    with pytest.raises(RuntimeError, match="compilation failed"):
        main.generate_cv("AI Engineer", DOC, project_id="proj-1")


def test_get_api_needs_session_cookie():
    with pytest.raises(ValueError, match="OVERLEAF_SESSION"):
        main.get_api()


def test_rename_pdf_uses_template_and_env_name(tmp_path, monkeypatch):
    monkeypatch.setenv("CANDIDATE_NAME", "Jane Doe")
    monkeypatch.setenv("CV_NAMING_TEMPLATE", "CV_{name}_{role}")
    tmp = tmp_path / "output.pdf"
    tmp.write_bytes(b"%PDF")
    assert main.rename_pdf(str(tmp), "Backend / Platform") == str(tmp_path / "CV_Jane_Doe_Backend_Platform.pdf")


def test_rename_pdf_enforces_max_length(tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_FILENAME_LENGTH", "20")
    tmp = tmp_path / "output.pdf"
    tmp.write_bytes(b"%PDF")
    with pytest.raises(ValueError, match="too long"):
        main.rename_pdf(str(tmp), "Very Long Role Name", candidate_name="Jane")


def test_extract_latex_without_document_returns_fenced_block():
    assert main.extract_latex("```tex\n\\section{Skills}\n```") == "\\section{Skills}"
