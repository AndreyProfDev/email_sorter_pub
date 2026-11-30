import shutil
from pathlib import Path

import pytest

from email_sorter.config import Config, load_config
from email_sorter.errors import ConfigError
from email_sorter.rules import load_rules

ROOT = Path(__file__).parents[1]

MINIMAL = """\
store: S
source_folder: Inbox
target_root: ""
rules_file: /config/rules.yaml
state_file: /data/state.json
first_run: now
bridge_command: [bridge, -u]
bridge_cwd: /bridge
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_and_values(tmp_path: Path) -> None:
    cfg = load_config(write(tmp_path, MINIMAL))
    assert cfg == Config(
        store="S",
        source_folder=("Inbox",),
        target_root=(),
        rules_file=Path("/config/rules.yaml"),
        state_file=Path("/data/state.json"),
        first_run="now",
        bridge_command=["bridge", "-u"],
        bridge_cwd="/bridge",
        poll_interval_s=30,
        overlap_s=60,
        bridge_timeout_s=10,
    )
    assert cfg.poll_interval_s == 30
    assert cfg.overlap_s == 60
    assert cfg.bridge_timeout_s == 10


def test_explicit_numbers_override_defaults(tmp_path: Path) -> None:
    text = MINIMAL + "poll_interval_s: 0\noverlap_s: 5\nbridge_timeout_s: 2.5\n"
    cfg = load_config(write(tmp_path, text))
    assert (cfg.poll_interval_s, cfg.overlap_s, cfg.bridge_timeout_s) == (0, 5, 2.5)


def test_paths_split_on_slash(tmp_path: Path) -> None:
    text = MINIMAL.replace("source_folder: Inbox", "source_folder: a/b").replace(
        'target_root: ""', "target_root: x/y/z"
    )
    cfg = load_config(write(tmp_path, text))
    assert cfg.source_folder == ("a", "b")
    assert cfg.target_root == ("x", "y", "z")


def test_empty_source_folder_is_store_root(tmp_path: Path) -> None:
    cfg = load_config(write(tmp_path, MINIMAL.replace("Inbox", '""')))
    assert cfg.source_folder == ()


@pytest.mark.parametrize("bad", ["a//b", "/a", "a/"])
def test_empty_segment_is_config_error(tmp_path: Path, bad: str) -> None:
    path = write(tmp_path, MINIMAL.replace("Inbox", f'"{bad}"'))
    with pytest.raises(ConfigError, match=r"empty folder name in path"):
        load_config(path)


def test_unknown_key_is_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="bogus"):
        load_config(write(tmp_path, MINIMAL + "bogus: 1\n"))


def test_missing_required_key_is_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="first_run"):
        load_config(write(tmp_path, MINIMAL.replace("first_run: now\n", "")))


def test_missing_file_is_config_error(tmp_path: Path) -> None:
    path = tmp_path / "absent.yaml"
    with pytest.raises(ConfigError, match=r"absent\.yaml: cannot read"):
        load_config(path)


def test_bad_yaml_is_config_error(tmp_path: Path) -> None:
    path = write(tmp_path, "a: [unclosed\n")
    with pytest.raises(ConfigError, match=r"config\.yaml: invalid YAML \(ParserError\)"):
        load_config(path)


def test_unsafe_yaml_tag_is_config_error(tmp_path: Path) -> None:
    path = write(tmp_path, MINIMAL.replace("Inbox", "!foo Inbox"))
    with pytest.raises(ConfigError, match=r"config\.yaml: invalid YAML \(ConstructorError\)"):
        load_config(path)


def test_utf8_file_is_read_as_utf8(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_bytes(MINIMAL.replace("Inbox", "Posteingang-ä").encode("utf-8"))
    assert load_config(path).source_folder == ("Posteingang-ä",)


def test_empty_file_is_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"config\.yaml: "):
        load_config(write(tmp_path, ""))


def test_example_config_loads() -> None:
    cfg = load_config(ROOT / "config.example.yaml")
    assert cfg.rules_file == Path("/config/rules.yaml")
    assert cfg.state_file == Path("/data/state.json")
    assert cfg.bridge_command[-2:] == ["-m", "email_sorter.bridge_server"]


def test_example_rules_load(tmp_path: Path) -> None:
    copy = tmp_path / "rules.yaml"
    shutil.copy(ROOT / "rules.example.yaml", copy)
    rules = load_rules(copy)
    assert [r.folder_path for r in rules] == [("Newsletters", "Tech"), ("Work",)]
