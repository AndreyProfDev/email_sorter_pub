import ast
import sys
from pathlib import Path

from email_sorter import bridge_protocol

SRC = Path(__file__).parents[1] / "src"
PACKAGE = "email_sorter"
TRAMPOLINE = "mutmut.mutation.trampoline"
COM_MODULES = {"win32com", "pywintypes"}


def _module_allowed(name: str, *, com: bool) -> bool:
    top = name.split(".")[0]
    if top in sys.stdlib_module_names or name == TRAMPOLINE:
        return True
    if com and top in COM_MODULES:
        return True
    return name in {PACKAGE, f"{PACKAGE}.bridge_protocol"} or name.startswith(
        f"{PACKAGE}.bridge_server"
    )


def _imported_modules(tree: ast.AST, package: str) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = package.split(".")
            base = ".".join(parts[: len(parts) - (node.level - 1)]) if node.level else ""
            module = ".".join(part for part in (base, node.module) if part)
            if module == PACKAGE:
                names.extend(f"{module}.{alias.name}" for alias in node.names)
            else:
                names.append(module)
    return names


def _violations(source: str, *, com: bool, package: str = PACKAGE) -> list[str]:
    modules = _imported_modules(ast.parse(source), package)
    return [m for m in modules if not _module_allowed(m, com=com)]


def test_third_party_import_is_flagged() -> None:
    assert _violations("import ruamel.yaml\n", com=False) == ["ruamel.yaml"]
    assert _violations("from ruamel import yaml\n", com=False) == ["ruamel"]


def test_stdlib_and_package_imports_are_allowed() -> None:
    source = (
        "import json\nfrom typing import Literal\n"
        "from email_sorter.bridge_protocol import MailSummary\n"
        "from email_sorter.bridge_server.serve import run\n"
        "import email_sorter.bridge_protocol\n"
    )
    assert _violations(source, com=False) == []


def test_other_package_modules_are_flagged() -> None:
    assert _violations("import email_sorter.state\n", com=False) == ["email_sorter.state"]
    assert _violations("from email_sorter.rules import model\n", com=False) == [
        "email_sorter.rules"
    ]
    assert _violations("from email_sorter import errors\n", com=False) == ["email_sorter.errors"]


def test_trampoline_import_is_allowed() -> None:
    source = "from mutmut.mutation.trampoline import trampoline\n"
    assert _violations(source, com=False) == []
    assert _violations("import mutmut.other\n", com=False) == ["mutmut.other"]


def test_com_modules_are_allowed_only_with_com() -> None:
    source = "import win32com.client\nimport pywintypes\n"
    assert _violations(source, com=True) == []
    assert _violations(source, com=False) == ["win32com.client", "pywintypes"]


def test_relative_imports_resolve_against_the_package() -> None:
    package = "email_sorter.bridge_server"
    assert _violations("from . import com\n", com=False, package=package) == []
    assert _violations("from .com import run\n", com=False, package=package) == []
    assert _violations("from .. import bridge_protocol\n", com=False, package=package) == []
    assert _violations("from ..state import State\n", com=False, package=package) == [
        "email_sorter.state"
    ]


def _checked_files() -> list[Path]:
    root = SRC / PACKAGE
    return [
        root / "__init__.py",
        root / "bridge_protocol.py",
        *sorted((root / "bridge_server").glob("**/*.py")),
    ]


def test_params_types_name_the_wire_keys() -> None:
    assert bridge_protocol.PingParams.__required_keys__ == frozenset()
    assert bridge_protocol.ResolveFoldersParams.__required_keys__ == {"store", "paths", "create"}
    assert bridge_protocol.ListNewParams.__required_keys__ == {"store_id", "folder_id", "since"}
    assert bridge_protocol.GetDetailsParams.__required_keys__ == {"store_id", "entry_ids"}
    assert bridge_protocol.MoveParams.__required_keys__ == {"store_id", "moves"}
    assert bridge_protocol.MoveEntry.__required_keys__ == {"entry_id", "folder_id"}
    assert bridge_protocol.ItemError.__required_keys__ == {"error"}


def test_the_real_files_are_clean() -> None:
    files = _checked_files()
    assert len(files) >= 2
    for path in files:
        relative = path.relative_to(SRC / PACKAGE).with_suffix("").parts
        package = ".".join((PACKAGE, *relative[:-1]))
        com = path.name == "com.py"
        source = path.read_text(encoding="utf-8")
        assert _violations(source, com=com, package=package) == [], path
