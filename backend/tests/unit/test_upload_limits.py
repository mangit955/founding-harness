import re
from pathlib import Path

from founding.api.routers.org import MARKDOWN_PATH, MAX_DOCUMENT_CHARS, MAX_DOCUMENTS

KNOWLEDGE_PAGE = Path(__file__).parents[3] / "web" / "src" / "admin" / "Knowledge.tsx"


def web_constant(name: str) -> str:
    found = re.search(rf"^const {name} = (.+);$", KNOWLEDGE_PAGE.read_text(), re.MULTILINE)
    assert found is not None, name
    return found.group(1)


def test_the_knowledge_page_checks_uploads_with_the_server_limits() -> None:
    assert web_constant("MARKDOWN_NAME") == f"/{MARKDOWN_PATH}/"
    assert int(web_constant("MAX_DOCUMENT_CHARS").replace("_", "")) == MAX_DOCUMENT_CHARS
    assert int(web_constant("MAX_DOCUMENTS").replace("_", "")) == MAX_DOCUMENTS
