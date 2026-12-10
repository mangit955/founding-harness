from founding.core.knowledge.chunking import MAX_CHUNK_CHARS, document_title, split_markdown

DOC = """# Pricing

## Starter

Starter is free.

## Growth

Growth costs $499 per month.
"""


def test_title_comes_from_the_first_heading() -> None:
    assert document_title(DOC, fallback="pricing") == "Pricing"
    assert document_title("no heading", fallback="pricing") == "pricing"


def test_one_chunk_per_section() -> None:
    chunks = split_markdown(DOC, "Pricing")
    assert [(c.heading, c.text) for c in chunks] == [
        ("Starter", "Starter is free."),
        ("Growth", "Growth costs $499 per month."),
    ]


def test_long_sections_are_split_by_paragraph() -> None:
    paragraph = "word " * 100
    body = "\n\n".join([paragraph] * 6)
    chunks = split_markdown(f"## Big\n\n{body}", "Doc")
    assert len(chunks) > 1
    assert all(len(c.text) <= MAX_CHUNK_CHARS for c in chunks)
