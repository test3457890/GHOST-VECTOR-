"""Guards for open dependency advisories described in docs/SECURITY.md."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _names(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            yield node.module or ""
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.Attribute):
            yield node.attr


def test_pillow_imagemath_is_not_used():
    """CVE-2026-137940 only affects PIL.ImageMath, and no fixed Pillow exists yet."""
    sources = [p for folder in ("app", "tools") for p in (ROOT / folder).rglob("*.py")]
    assert sources
    users = [
        str(p.relative_to(ROOT))
        for p in sources
        if any("ImageMath" in name.split(".") for name in _names(p))
    ]
    assert users == []
