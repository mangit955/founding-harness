import ast
import io
import re
import shutil
import subprocess
import tokenize
from collections.abc import Callable
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]

TOOL_DIRECTIVE = re.compile(
    r"(#\s*(type:\s*ignore(\[[\w, -]+\])?|noqa(:\s*[A-Z]+[0-9]+(,\s*[A-Z]+[0-9]+)*)?"
    r"|pragma:\s*no\s+cover|fmt:\s*(off|on|skip))\s*)+"
)
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'")
HASH_COMMENT = re.compile(r"(^|\s)#")
HASH_COMMENT_FILES = re.compile(
    r"(^|/)(Dockerfile|Makefile|\.dockerignore|\.gitignore|\.env\.example)$"
    r"|\.(ya?ml|toml|ini|cfg|sh)$"
)
WEB_DIR = "web/"


def python_comments(source: str) -> list[int]:
    found: list[int] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        line = token.start[0]
        if line == 1 and token.string.startswith("#!"):
            continue
        if TOOL_DIRECTIVE.fullmatch(token.string):
            continue
        found.append(line)
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            found.append(node.lineno)
    return sorted(found)


def hash_comments(source: str) -> list[int]:
    return [
        number
        for number, line in enumerate(source.splitlines(), start=1)
        if HASH_COMMENT.search(QUOTED.sub("", line))
    ]


def scanner_for(path: str) -> Callable[[str], list[int]] | None:
    if path.endswith(".py"):
        return python_comments
    if HASH_COMMENT_FILES.search(path):
        return hash_comments
    return None


def comments_in(path: str, source: str) -> list[int]:
    scanner = scanner_for(path)
    return scanner(source) if scanner else []


def checked_files() -> list[str]:
    git = shutil.which("git")
    assert git is not None
    listed = subprocess.run(  # noqa: S603
        [git, "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return [
        path
        for path in listed
        if not path.startswith(WEB_DIR)
        and scanner_for(path) is not None
        and (REPO_ROOT / path).is_file()
    ]


def test_the_repo_has_no_comments_outside_docs() -> None:
    files = checked_files()
    assert "backend/src/founding/api/main.py" in files
    offenders = {
        path: lines
        for path in files
        if (lines := comments_in(path, (REPO_ROOT / path).read_text()))
    }
    assert offenders == {}


@pytest.mark.parametrize(
    ("source", "lines"),
    [
        ("x = 1  # why\n", [1]),
        ("# alone\nx = 1\n", [1]),
        ('def f() -> None:\n    """Doc."""\n', [2]),
        ('"""Module doc."""\n', [1]),
        ('class A:\n    """Doc."""\n', [2]),
        ('x = 1\n"stray string used as a note"\n', [2]),
        ('x = "# not a comment"\n', []),
        ("x = f(1)  # type: ignore[arg-type]\n", []),
        ("import os  # noqa: F401\n", []),
        ("import os  # noqa: F401 because it registers tables\n", [1]),
        ("x = f(1)  # type: ignore[arg-type] the stub is wrong\n", [1]),
        ("x = f(1)  # type: ignore[arg-type]  # noqa: E501\n", []),
        ("#!/usr/bin/env python\nx = 1\n", []),
    ],
)
def test_python_comments_are_found_and_tool_directives_are_kept(
    source: str, lines: list[int]
) -> None:
    assert python_comments(source) == lines


@pytest.mark.parametrize(
    ("path", "source", "lines"),
    [
        ("compose.yaml", "a: 1 # why\n", [1]),
        ("compose.yaml", "# header\na: 1\n", [1]),
        ("compose.yaml", 'a: "x # y"\nb: http://h/#frag\n', []),
        ("Dockerfile", "FROM x\n# stage\n", [2]),
        ("Makefile", "up: ## help text\n", [1]),
        ("web/src/main.tsx", "// not checked here\n", []),
    ],
)
def test_config_comments_are_found(path: str, source: str, lines: list[int]) -> None:
    assert comments_in(path, source) == lines


@pytest.mark.parametrize("name", [".DS_Store", "logo.png", "uv.lock", "notes.md"])
def test_files_without_a_comment_syntax_are_never_read(name: str) -> None:
    assert scanner_for(name) is None
