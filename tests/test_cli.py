import logging
import re
from pathlib import Path

import pytest
from cli_helpers import errors, write_config, write_rules

from email_sorter.cli import configure_logging, main
from email_sorter.state import State, load_state


def test_ping_prints_the_pong(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ping", "--config", str(write_config(tmp_path))]) == 0
    assert capsys.readouterr().out == '{"pong": true}\n'


def test_ping_failure_logs_one_error_and_returns_one(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert main(["ping", "--config", str(write_config(tmp_path, "eof"))]) == 1
    [line] = errors(caplog)
    assert line.startswith("ping failed: ")


def test_run_once_logs_one_warning_and_keeps_the_first_run_state(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_rules(tmp_path)

    def no_second_poll(_seconds: float) -> None:
        pytest.fail("--once slept for a second poll")

    argv = ["run", "--once", "--config", str(write_config(tmp_path, "eof"))]
    assert main(argv, sleep=no_second_poll) == 0
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert warnings[0].startswith("poll failed: ")
    assert load_state(tmp_path / "state.json") == State(None, {})


def test_run_without_a_rules_file_returns_one(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert main(["run", "--once", "--config", str(write_config(tmp_path))]) == 1
    [line] = errors(caplog)
    assert "rules.yaml" in line


def test_missing_first_run_returns_one_with_one_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config = write_config(tmp_path, first_run=None)
    assert main(["ping", "--config", str(config)]) == 1
    [line] = errors(caplog)
    assert line.startswith(f"{config}: ")
    assert "first_run" in line


def test_source_folder_with_trailing_slash_returns_one(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config = write_config(tmp_path, source_folder="Inbox/")
    assert main(["ping", "--config", str(config)]) == 1
    [line] = errors(caplog)
    assert "empty folder name in path 'Inbox/'" in line


def test_a_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2
    assert "the following arguments are required: command" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "text"),
    [
        (["--help"], "sort the source folder"),
        (["--help"], "ask the bridge to answer"),
        (["--help"], "serve the rules editor"),
        (["run", "--help"], "poll once and exit"),
    ],
)
def test_help_text(capsys: pytest.CaptureFixture[str], argv: list[str], text: str) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(argv)
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: email-sorter")
    assert f" {text}\n" in out


@pytest.mark.parametrize(
    "argv", [["run"], ["ping"], ["ui", "--static-dir", "d"]], ids=["run", "ping", "ui"]
)
def test_config_is_required(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(argv)
    assert exit_info.value.code == 2
    assert "the following arguments are required: --config" in capsys.readouterr().err


def test_ui_requires_a_static_dir(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["ui", "--config", "c.yaml"])
    assert exit_info.value.code == 2
    assert "the following arguments are required: --static-dir" in capsys.readouterr().err


def test_configure_logging_sets_info_level_and_format(
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    root.handlers.clear()
    try:
        configure_logging()
        logging.getLogger("email_sorter.poll").info("hi")
        level = root.level
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)
    assert level == logging.INFO
    assert re.fullmatch(
        r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} INFO email_sorter\.poll hi\n",
        capsys.readouterr().err,
    )
