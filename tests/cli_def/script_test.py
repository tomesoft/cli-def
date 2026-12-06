from pathlib import Path
import re

import pytest

from cli_def.core.parser import CliDefParser
from cli_def.runtime import CliEvent
from cli_def.runtime.handler_support import cli_def_handler
from cli_def.script.handlers.dump import dump_cli_def, run_dump
from cli_def.script.handlers.sketch import render_sketch
from cli_def import __version__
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


@pytest.mark.parametrize("argv", [
    ["--help", "--backend", "native"],
    ["--backend", "native", "--help"],
    ["--backend", "native", "-h"],
])
def test_native_cli_root_help_includes_early_options(argv, capsys):
    from cli_def.runtime import CliSession

    cli_def = load_builtin_cli_def()
    assert cli_def is not None
    session = CliSession(cli_def)
    assert session._handle_builtin(":help")
    repl_help = capsys.readouterr().out

    assert main(argv) == 0
    cli_help = capsys.readouterr().out
    assert cli_help.startswith(repl_help)
    assert "Early options:" not in repl_help
    assert "Early options:" in cli_help
    for option in ("--verbose", "-v", "--debug", "-d", "--backend"):
        assert option in cli_help
    plain_help = re.sub(r"\x1b\[[0-9;]*m", "", cli_help)
    assert "argparse, click, native" in " ".join(plain_help.split())


def test_native_cli_leaf_help_includes_usage(capsys):
    assert main(["repl", "--help", "--backend", "native"]) == 0
    output = capsys.readouterr().out
    usage = output.splitlines()[0]
    assert "\x1b[" in usage
    assert re.sub(r"\x1b\[[0-9;]*m", "", usage) == (
        "usage: cli-def repl [-h] [--file [CLI_DEF_FILE]] [--no-ctx-propagate]"
    )


@pytest.mark.parametrize("backend", ["argparse", "native", "click"])
def test_cli_early_parse_does_not_use_argparse_builder(backend, monkeypatch, capsys):
    from cli_def.backend.argparse import ArgparseBuilder

    if backend == "click":
        pytest.importorskip("click")

    def fail_if_called(*args, **kwargs):
        pytest.fail("argparse early parser was used")

    monkeypatch.setattr(ArgparseBuilder, "build_early_argparse", fail_if_called)
    assert main(["--backend", backend, "sketch", "tool"]) == 0
    assert 'key = "tool"' in capsys.readouterr().out


@pytest.mark.parametrize("backend_first", [True, False])
def test_main_selects_and_propagates_native_backend(
        tmp_path, monkeypatch, capsys, backend_first):
    from cli_def.runtime import CliRunner

    cli_file = tmp_path / "example.toml"
    cli_file.write_text(
        '[cli]\nkey = "Example"\nargs = [{key = "name"}]\n',
        encoding="utf-8",
    )
    executions = []
    execute_native = CliRunner._execute_native

    def record_native(runner, argv):
        executions.append(runner.cli_def.key)
        return execute_native(runner, argv)

    monkeypatch.setattr(CliRunner, "_execute_native", record_native)
    argv = ["run", str(cli_file), "Ada"]
    if backend_first:
        argv = ["--backend", "native", *argv]
    else:
        argv = ["run", "--backend", "native", str(cli_file), "Ada"]

    assert main(argv) == 0
    assert executions == ["cli-def", "Example"]
    assert "'name': 'Ada'" in capsys.readouterr().out


@pytest.mark.parametrize("propagate", [True, False])
def test_repl_uses_selected_backend_and_survives_reload(
        tmp_path, monkeypatch, capsys, propagate):
    from cli_def.runtime import CliRunner, CliSession

    cli_file = tmp_path / "example.toml"
    cli_file.write_text(
        '[cli]\nkey = "Example"\n[cli.greet]\nargs = [{key = "name"}]\n',
        encoding="utf-8",
    )
    executions = []
    execute_native = CliRunner._execute_native
    execute_argparse = CliRunner._execute_argparse

    def record_native(runner, argv):
        executions.append((runner.cli_def.key, "native"))
        return execute_native(runner, argv)

    def record_argparse(runner, argv):
        executions.append((runner.cli_def.key, "argparse"))
        return execute_argparse(runner, argv)

    lines = ["greet Ada", ":reload", "greet Bob", ":exit"]
    if propagate:
        lines = ["greet", "greet --help", *lines]
    inputs = iter(lines)
    monkeypatch.setattr(CliRunner, "_execute_native", record_native)
    monkeypatch.setattr(CliRunner, "_execute_argparse", record_argparse)
    monkeypatch.setattr(CliSession, "_read_line", lambda self, prompt: next(inputs))
    argv = ["--backend", "native", "repl", "--file", str(cli_file)]
    if not propagate:
        argv.append("--no-ctx-propagate")

    assert main(argv) == 0
    backend = "native" if propagate else "argparse"
    expected_child_calls = 4 if propagate else 2
    assert executions == [("cli-def", "native")] + [
        ("Example", backend)
    ] * expected_child_calls
    captured = capsys.readouterr()
    output = captured.out
    assert "'name': 'Ada'" in output
    assert "'name': 'Bob'" in output
    assert output.count("-> out[") == 2
    if propagate:
        assert "Missing required argument" in captured.err


@pytest.mark.parametrize("option", ["--version", "-V"])
def test_main_prints_version(option, capsys):
    assert main([option]) == 0
    assert capsys.readouterr().out == f"cli-def {__version__}\n"


def test_render_sketch_from_command_line():
    snippet = render_sketch(
        [
            "acme",
            "deploy",
            "artifact.zip",
            "--env",
            "prod",
            "--force",
            "--count=3",
            "-v",
        ]
    )

    assert '[cli]\nkey = "acme"' in snippet
    assert "[cli.deploy]" in snippet
    assert '{key="arg1", mult=1, type="str"}' in snippet
    assert '{key="env", option="--env", mult=1, type="str"}' in snippet
    assert '{key="force", option="--force", is_flag=true, default=false}' in snippet
    assert '{key="count", option="--count", mult=1, type="int"}' in snippet
    assert '{key="v", option="-v", is_flag=true, default=false}' in snippet
    assert CliDefParser().parse_from_toml_text(snippet) is not None


def test_render_sketch_accepts_quoted_line_and_repeated_option():
    snippet = render_sketch(
        'tool sync --include one --include two'
    )

    assert (
        '{key="include", option="--include", mult=1, type="str", action="append"}'
        in snippet
    )


def test_render_sketch_infers_string_choices():
    snippet = render_sketch("myapp show --level {high,mid,low}")

    assert (
        '{key="level", option="--level", mult=1, type="str", '
        'choices=["high", "mid", "low"]}'
        in snippet
    )
    assert CliDefParser().parse_from_toml_text(snippet) is not None


def test_render_sketch_infers_integer_and_positional_choices():
    snippet = render_sketch(["tool", "select", "--port={1,2,3}", "{4,5}"])

    assert 'choices=[1, 2, 3]' in snippet
    assert '{key="arg1", mult=1, type="int", choices=[4, 5]}' in snippet


def test_render_sketch_marks_bracketed_option_as_optional():
    snippet = render_sketch("tool show [--level {1,2,3}]")

    assert (
        '{key="level", option="--level", mult="?", type="int", choices=[1, 2, 3]}'
        in snippet
    )
    assert CliDefParser().parse_from_toml_text(snippet) is not None


def test_render_sketch_marks_bracketed_positional_and_flag():
    snippet = render_sketch(["tool", "show", "[name]", "[--force]"])

    assert '{key="arg1", mult="?", type="str"}' in snippet
    assert '{key="force", option="--force", is_flag=true, default=false}' in snippet


def test_render_sketch_does_not_consume_value_after_closed_optional_group():
    snippet = render_sketch("tool build [--release] FILE+")

    assert '{key="release", option="--release", is_flag=true, default=false}' in snippet
    assert '{key="file", mult="+", type="str"}' in snippet


def test_render_sketch_keeps_separate_optional_groups_separate():
    snippet = render_sketch("tool build [--release] [FILE]")

    assert '{key="release", option="--release", is_flag=true, default=false}' in snippet
    assert '{key="file", mult="?", type="str"}' in snippet


@pytest.mark.parametrize(
    ("placeholder", "expected_mult"),
    [
        ("FILE", "1"),
        ("FILE?", "?"),
        ("FILE*", "*"),
        ("FILE+", "+"),
        ("FILE...", "+"),
    ],
)
def test_render_sketch_infers_placeholder_multiplicity(
        placeholder, expected_mult):
    snippet = render_sketch(["tool", "copy", placeholder])

    expected = (
        '{key="file", mult=1, type="str"}'
        if expected_mult == "1"
        else f'{{key="file", mult="{expected_mult}", type="str"}}'
    )
    assert expected in snippet


def test_render_sketch_treats_placeholder_after_cli_as_positional():
    snippet = render_sketch("tool FILE...")

    assert "[cli.FILE]" not in snippet
    assert '{key="file", mult="+", type="str"}' in snippet


def test_render_sketch_infers_option_value_placeholder_multiplicity():
    snippet = render_sketch("tool publish --tag TAG* [--source PATH+]")

    assert '{key="tag", option="--tag", mult="*", type="str"}' in snippet
    assert '{key="source", option="--source", mult="+", type="str"}' in snippet


def test_render_sketch_rejects_unbalanced_optional_brackets():
    with pytest.raises(ValueError, match="unclosed"):
        render_sketch("tool show [--level 1")

    with pytest.raises(ValueError, match="unexpected"):
        render_sketch("tool show --level 1]")


def test_sketch_command_prints_snippet_and_reports_missing_input(capsys):
    assert main([
        "sketch",
        "--",
        "acme",
        "deploy",
        "--force",
    ]) == 0
    assert "[cli.deploy]" in capsys.readouterr().out

    assert main(["sketch"]) == 1
    assert "a command line is required" in capsys.readouterr().out

    with pytest.raises(ValueError, match="must start with an executable"):
        render_sketch(["--force"])


def test_sketch_help_is_handled_before_example(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["sketch", "--help"])

    assert exc.value.code == 0
    output = capsys.readouterr().out
    assert "usage: cli-def sketch" in output
    assert "--interactive" in output


def test_sketch_can_include_help_in_example(capsys):
    assert main(["sketch", "--", "tool", "show", "--help"]) == 0

    output = capsys.readouterr().out
    assert '{key="help", option="--help", is_flag=true, default=false}' in output


@pytest.mark.parametrize("interactive_option", ["--interactive", "-I"])
def test_sketch_interactive_mode(
        interactive_option, monkeypatch, capsys):
    commands = iter([
        "tool build --release",
        "",
        "exit",
    ])
    monkeypatch.setattr("builtins.input", lambda prompt: next(commands))

    assert main(["sketch", interactive_option]) == 0

    output = capsys.readouterr().out
    assert "[cli.build]" in output
    assert '{key="release", option="--release", is_flag=true, default=false}' in output


def test_sketch_interactive_eof(monkeypatch, capsys):
    def end_input(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", end_input)

    assert main(["sketch", "-I"]) == 0
    assert capsys.readouterr().out == "\n"
