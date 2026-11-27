import argparse
import logging

import pytest

from cli_def.core.parser import CliDefParser
from cli_def.runtime import (
    CliHandlerResult,
    CliHandlerResultKind,
    CliResult,
    CliRunner,
    CliRuntimeContext,
    CliSession,
)
from cli_def.runtime.result import ResultStore, ResultView
from cli_def.runtime.utils import (
    get_logging_level,
    get_logging_level_name,
    make_runtime_context,
    setup_logging,
)


def load_minimum():
    from pathlib import Path

    path = Path(__file__).parent.parent.parent / "data" / "cli_def_minimum.toml"
    cli_def = CliDefParser().parse_from_toml(path)
    assert cli_def is not None
    return cli_def


def test_result_store_and_result_view():
    store = ResultStore()
    assert store.last() is None
    assert store.len() == 0
    assert store.all() == []

    result = CliHandlerResult(
        defpath="/Demo",
        kind=CliHandlerResultKind.FAILED,
        data={"answer": 42},
        message="failed",
    )
    store.add(result)

    assert store.last() is result
    assert store.get(0) is result
    assert store.len() == 1
    assert store.all() == [result]
    assert store.all_data()[0]["kind"] == "FAILED"

    view = ResultView(result)
    assert view["answer"] == 42
    assert repr(view) == "{'answer': 42}"
    assert len(view) == 1
    assert bool(view)
    assert list(view) == ["answer"]
    assert "answer" in view

    cli_result = CliResult([result])
    assert cli_result.all_data()[0]["defpath"] == "/Demo"


def test_make_runtime_context_and_logging():
    assert make_runtime_context() == CliRuntimeContext()

    default = CliRuntimeContext(lang="ja", extra={"default": True})
    args = argparse.Namespace(
        debug=True,
        verbose=False,
        lang="fr",
        backend="click",
        value=7,
        _internal="hidden",
    )
    ctx = make_runtime_context(args, default)
    assert ctx.debug
    assert ctx.verbose is False
    assert ctx.lang == "fr"
    assert ctx.backend == "click"
    assert ctx.extra == {"value": 7}

    setup_logging(CliRuntimeContext(debug=True))
    assert get_logging_level() == logging.DEBUG
    assert get_logging_level_name() == "DEBUG"

    setup_logging(CliRuntimeContext(verbose=True))
    assert get_logging_level() == logging.INFO

    setup_logging(CliRuntimeContext())
    assert get_logging_level() == logging.WARNING


def test_runner_normalizes_arguments_and_exit_codes():
    cli_def = load_minimum()
    runner = CliRunner(
        cli_def,
        dry_run_handler=lambda event: CliHandlerResult(
            defpath=event.command.defpath,
            data=event.params,
        ),
    )

    assert isinstance(runner._normalize_argv(None), list)
    assert runner._normalize_argv("hello world") == ["hello", "world"]
    runner.ctx = runner._make_context()
    assert runner._determine_backend() == "argparse"
    assert runner.compute_exit_code([]) == 0
    assert runner.compute_exit_code([
        CliHandlerResult(defpath="/x", kind=CliHandlerResultKind.FAILED),
    ]) == 1

    result = runner.run([])
    assert result.exit_code == 0
    assert len(result.results) == 1


def test_runner_capture_and_click_backend():
    cli_def = load_minimum()
    runner = CliRunner(
        cli_def,
        dry_run_handler=lambda event: {"ok": True},
    )

    result, out, err = runner.run_and_capture([])
    assert result.exit_code == 0
    assert out == ""
    assert err == ""

    ctx = CliRuntimeContext(backend="click")
    runner.default_ctx = ctx
    click_result = runner.run([])
    assert click_result.exit_code == 0
    assert runner.backend == "click"


def test_session_reload_builtins_modes_and_eval(tmp_path):
    cli_def = load_minimum()
    session = CliSession(
        cli_def,
        cli_def_file=str(tmp_path / "missing.toml"),
    )

    assert session._make_prog_name() == "MinimumCLI"
    assert session.reload_from_file() is False

    source = '[cli]\nkey = "Reloaded"\nhelp = "Reloaded help"\n'
    assert session.reload_from_text(source)
    assert session.cli_def.key == "Reloaded"
    assert session._make_prog_name() == "Reloaded"
    assert session.reload_from_text("title = 'not cli'") is False

    session._setup_initial_prompt(None)
    assert session._make_prompt().strip() == "cli-def>"
    session.push_repl_mode("eval", lambda _, line: True, "eval>> ")
    assert session.pop_repl_mode()
    assert not session.pop_repl_mode()

    with pytest.raises(EOFError):
        session._handle_builtin("exit")
    with pytest.raises(EOFError):
        session._handle_builtin("quit")

    assert session._handle_builtin("unknown") is False
    assert session._handle_builtin(">") is True
    assert session.pop_repl_mode()


def test_session_keeps_pre_dispatch_hook_after_reload():
    cli_def = load_minimum()
    seen = []
    session = CliSession(cli_def, fallback_handler=lambda event: None,
                         pre_dispatch_hook=lambda event: seen.append(event.command.key))

    assert session.execute_line("").exit_code == 0
    assert session.reload_from_text('[cli]\nkey = "Reloaded"\n')
    assert session.execute_line("").exit_code == 0
    assert seen == ["MinimumCLI", "Reloaded"]


def test_session_keeps_strict_spec_type_mode_after_reload():
    cli_def = load_minimum()
    session = CliSession(cli_def, fallback_handler=lambda event: None,
                         spec_type_mode="strict")
    source = """
[cli]
key = "Reloaded"
args = [{key = "name", spec_type = "unknown"}]
"""
    assert session.reload_from_text(source)
    result = session.execute_line("value")
    assert result.exit_code == 1
    message = result.results[0].message
    assert message is not None
    assert "Unknown spec type: 'unknown'" in message


def test_repl_runs_command_and_exposes_results_to_eval(monkeypatch, capsys):
    from pathlib import Path

    path = Path(__file__).parent.parent.parent / "data" / "cli_def_command.toml"
    cli_def = CliDefParser().parse_from_toml(path)
    assert cli_def is not None
    inputs = iter(["command1", ">", "len(out)", "", "exit"])
    prompts = []

    def read_line(prompt):
        prompts.append(prompt)
        return next(inputs)

    monkeypatch.setattr("builtins.input", read_line)
    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)
    session = CliSession(cli_def, fallback_handler=lambda event: {"ok": True})

    session.repl()

    assert session.result_store.len() == 1
    assert session.result_store.last().data == {"ok": True}
    assert "eval>>" in prompts[2]
    output = capsys.readouterr().out
    assert "-> out[0]" in output
    assert "\n1\n" in output
