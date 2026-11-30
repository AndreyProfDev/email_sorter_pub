from pathlib import Path

from email_sorter.rules import load_rules
from email_sorter.rules.edit import apply, read, save
from email_sorter.rules.edit_ops import Op

TEXT = (
    "News:\n"
    "  Tech:\n"
    "    - id: 1\n"
    "      from:\n"
    '        ends_with: ["@x.com"]\n'
    "    - id: 2\n"
    "      from:\n"
    "        in: [news@x.com, 'a@b.com', \"c@d.com\"]\n"
    "        not_in: [spam@x.com]\n"
    "      subject:\n"
    "        contains: [deal]\n"
    "    - id: 3\n"
    "      body:\n"
    "        contains: [hello]\n"
    "Work:\n"
    "  - id: 7\n"
    "    to:\n"
    "      in: [me@x.com]\n"
)
SOLO = "News:\n  - id: 1\n    from:\n      in: [a@x.com]\n"


def edited(tmp_path: Path, op: Op, text: str = TEXT) -> str:
    """Write `text`, apply `op` through read/apply/save and return the saved file."""
    path = tmp_path / "rules.yaml"
    path.write_text(text)
    doc, version = read(path)
    apply(doc, op)
    save(path, doc, version)
    return path.read_text()


def folder_of(tmp_path: Path) -> dict[int, tuple[str, ...]]:
    return {rule.id: rule.folder_path for rule in load_rules(tmp_path / "rules.yaml")}


def ids_in(tmp_path: Path, *folder: str) -> list[int]:
    return [rule.id for rule in load_rules(tmp_path / "rules.yaml") if rule.folder_path == folder]
