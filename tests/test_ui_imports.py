import ast
from pathlib import Path

from test_bridge_imports import _imported_modules

SRC = Path(__file__).parents[1] / "src"
PACKAGE = "email_sorter"
UI = f"{PACKAGE}.ui"


def _ui_imports(source: str, package: str = PACKAGE) -> list[str]:
    modules = _imported_modules(ast.parse(source), package)
    return [m for m in modules if m == UI or m.startswith(f"{UI}.")]


def test_a_ui_import_is_flagged() -> None:
    assert _ui_imports("from email_sorter.ui import server\n") == ["email_sorter.ui"]
    assert _ui_imports("import email_sorter.ui.server\n") == ["email_sorter.ui.server"]
    assert _ui_imports("from email_sorter.state import State\n") == []


def test_no_file_outside_ui_imports_it() -> None:
    root = SRC / PACKAGE
    files = [p for p in root.rglob("*.py") if p.relative_to(root).parts[0] != "ui"]
    assert len(files) > 10
    for path in files:
        package = ".".join((PACKAGE, *path.relative_to(root).parts[:-1]))
        assert _ui_imports(path.read_text(encoding="utf-8"), package) == [], path
