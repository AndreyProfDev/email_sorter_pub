from pathlib import Path

import pytest

from email_sorter.errors import ConfigError
from email_sorter.rules.folders import walk_folders
from email_sorter.rules.yaml_nodes import parse_text

PATH = Path("rules.yaml")
NEEDS = "needs a mapping of subfolders or a non-empty list of rules"


def test_valid_tree_yields_nested_paths_in_file_order() -> None:
    doc = parse_text(
        "A:\n  B:\n    - {id: 1}\n    - {id: 2}\n  C:\n    - {id: 3}\nD:\n  - {id: 4}\n",
    )
    found = walk_folders(doc, PATH)
    assert [(folder, dict(node)) for folder, node in found] == [
        (("A", "B"), {"id": 1}),
        (("A", "B"), {"id": 2}),
        (("A", "C"), {"id": 3}),
        (("D",), {"id": 4}),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "rules.yaml:1: rules file must be a non-empty mapping of folders"),
        ("{}\n", "rules.yaml:1: rules file must be a non-empty mapping of folders"),
        ("- a\n", "rules.yaml:1: rules file must be a non-empty mapping of folders"),
        ("x: 1\n", f"rules.yaml:1: folder 'x' {NEEDS}"),
        ("ok:\n  - {id: 1}\nx: text\n", f"rules.yaml:3: folder 'x' {NEEDS}"),
        ("A:\n  x:\n", f"rules.yaml:2: folder 'A/x' {NEEDS}"),
        ("A:\n  x: []\n", f"rules.yaml:2: folder 'A/x' {NEEDS}"),
        ("A:\n  x: {}\n", f"rules.yaml:2: folder 'A/x' {NEEDS}"),
        (
            "A:\n  - {id: 1}\n  - text\n",
            "rules.yaml:3: folder 'A' lists an item that is not a rule",
        ),
        (
            "A:\n  - {id: 1}\n  - [x]\n",
            "rules.yaml:3: folder 'A' lists an item that is not a rule",
        ),
        (
            "'': [{id: 1}]\n",
            "rules.yaml:1: folder name '' must be a non-empty string without '/'",
        ),
        (
            "ok: [{id: 1}]\nA/B: [{id: 1}]\n",
            "rules.yaml:2: folder name 'A/B' must be a non-empty string without '/'",
        ),
        (
            "A:\n  7: [{id: 1}]\n",
            "rules.yaml:2: folder name 7 must be a non-empty string without '/'",
        ),
    ],
)
def test_invalid_trees_name_the_line(text: str, message: str) -> None:
    with pytest.raises(ConfigError) as err:
        walk_folders(parse_text(text), PATH)
    assert str(err.value) == message
