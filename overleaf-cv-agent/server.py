# server.py
import os
from pathlib import Path
import sys

if sys.version_info < (3, 10):
    sys.exit("overleaf-cv-agent needs Python 3.10 or newer (found %d.%d)." % sys.version_info[:2])

# Ensure project root is in python path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Load environment variables from .env
try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(PROJECT_ROOT.parent / ".env")  # suite-wide .env, if any
except ImportError:
    pass

# Compatible with both mcp 2.x (MCPServer) and mcp 1.x (FastMCP)
try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:
    from mcp.server.fastmcp import FastMCP

from main import CVGenerationDisabled, count_pdf_pages, generate_cv, get_backend

mcp = FastMCP("Overleaf CV Compiler")


@mcp.tool()
def compile_cv(
    role: str,
    latex_content: str,
    project_id: str = None,
    candidate_name: str = None,
) -> str:
    """Compile a tailored LaTeX resume into a PDF and save it locally.

    The PDF is compiled on Overleaf or on this machine, depending on CV_BACKEND in .env.

    Args:
        role: Target role slug (e.g. 'Agent_Dev', 'AI_Engineer', 'Fullstack').
        latex_content: The full, tailored LaTeX source code of the resume.
        project_id: Optional Overleaf project ID override if different from .env (Overleaf backend only).
        candidate_name: Optional candidate name override if different from .env.

    Returns:
        The local file path where the compiled PDF is saved, including page count validation.
    """
    try:
        pdf_path = generate_cv(
            role=role,
            latex_source=latex_content,
            project_id=project_id,
            candidate_name=candidate_name,
            out_dir=str(PROJECT_ROOT / "out"),
            allow_path=False,  # latex_content is source text; never open it as a local file
        )
        abs_path = os.path.abspath(pdf_path)
        pages = count_pdf_pages(abs_path)

        if pages > 1:
            return (
                f"WARNING: PDF compiled and saved to '{abs_path}', but it is {pages} PAGES LONG! "
                f"The resume must fit on exactly 1 page. Please trim bullet points or consolidate content."
            )
        return f"SUCCESS: 1-page PDF successfully compiled and saved to: {abs_path}"
    except CVGenerationDisabled as e:
        return f"SKIPPED: {e}"
    except Exception as e:
        try:
            where = " locally" if get_backend() == "local" else " on Overleaf"
        except ValueError:
            where = ""
        return f"ERROR compiling CV{where}: {e}"


if __name__ == "__main__":
    mcp.run()
