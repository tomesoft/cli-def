from pathlib import Path

import pytest

from cli_def.runtime import CliEvent
from cli_def.runtime.handler_support import cli_def_handler
from cli_def.script.handlers.dump import dump_cli_def, run_dump
from cli_def.script.main import main
from cli_def.script.common import load_builtin_cli_def, print_handler


def data_path() -> Path:
    return Path(__file__).parent.parent / "data"


def test_load_builtin_cli_def_and_print_handler(capsys):
    cli_def = load_builtin_cli_def()
    assert cli_def is not None
    assert cli_def.key == "cli-def"

    from cli_def.core.resolver import CliDefResolver

    resolved = CliDefResolver().resolve(cli_def)
    command = resolved.find_by_defpath("/cli-def/dump")
    event = CliEvent(
        path="/cli-def/dump",
        command=command,
        params={"cli_def_file": "demo.toml"},
        extra_args=["extra"],
    )
    print_handler(event)

    output = capsys.readouterr().out
    assert "=== fallback handler ===" in output
    assert "/cli-def/dump" not in output
    assert "extra" in output


def test_dump_cli_def_raw_resolved_and_missing(tmp_path, capsys):
    source = data_path() / "cli_def_simple.toml"

    raw_table = dump_cli_def(source, as_help=False, show_resolved=False)
    resolved_table = dump_cli_def(source, as_help=True, show_resolved=True)
    assert raw_table is not None
    assert resolved_table is not None
    assert dump_cli_def(tmp_path / "missing.toml", as_help=False, show_resolved=False) is None


def test_run_dump_missing_file(tmp_path):
    from cli_def.core.resolver import CliDefResolver
    from cli_def.core.parser import CliDefParser

    raw = CliDefParser().parse_from_toml(data_path() / "cli_def_simple.toml")
    resolved = CliDefResolver().resolve(raw)
    command = resolved.find_by_defpath("/SimpleCLI")

    missing = tmp_path / "missing.toml"
    event = CliEvent(
        path="/SimpleCLI",
        command=command,
        params={"cli_def_file": str(missing), "as_help": False, "show_resolved": False},
    )
    result = run_dump(event)

    assert result.message is not None
    assert "TOML not found" in result.message


def test_main_help_and_no_args():
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
