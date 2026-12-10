"""Split a markdown document into chunks: one per section, long sections split by paragraph.

Short, self-contained chunks make citations precise: a citation points at one section,
not a whole file.
"""

from dataclasses import dataclass

MAX_CHUNK_CHARS = 1200


@dataclass(frozen=True)
class TextChunk:
    heading: str
    text: str


def document_title(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def split_markdown(markdown: str, title: str) -> list[TextChunk]:
    sections: list[tuple[str, list[str]]] = [(title, [])]
    for line in markdown.splitlines():
        if line.startswith("## ") or line.startswith("### "):
            sections.append((line.lstrip("#").strip(), []))
        elif line.startswith("# "):
            continue  # the document title, already known
        else:
            sections[-1][1].append(line)

    chunks: list[TextChunk] = []
    for heading, lines in sections:
        body = "\n".join(lines).strip()
        if body:
            chunks.extend(TextChunk(heading, part) for part in _split_long(body))
    return chunks


def _split_long(body: str) -> list[str]:
    if len(body) <= MAX_CHUNK_CHARS:
        return [body]
    parts: list[str] = []
    current = ""
    for paragraph in body.split("\n\n"):
        if current and len(current) + len(paragraph) > MAX_CHUNK_CHARS:
            parts.append(current.strip())
            current = ""
        current += paragraph + "\n\n"
    if current.strip():
        parts.append(current.strip())
    return parts
