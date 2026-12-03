import argparse
import logging
import re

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
from cli_def.runtime.session import CliReplCompleter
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
    prompt = session._make_prompt()
    assert "\x1b[" in prompt
    assert re.sub(r"\x1b\[[0-9;]*m", "", prompt).strip() == "cli-def>"
    session.push_repl_mode("eval", lambda _, line: True, "eval>> ")
    mode_prompt = session._make_prompt()
    assert re.sub(r"\x1b\[[0-9;]*m", "", mode_prompt) == "cli-def>eval>> "
    assert session.pop_repl_mode()
    assert not session.pop_repl_mode()

    with pytest.raises(EOFError):
        session._handle_builtin("exit")
    with pytest.raises(EOFError):
        session._handle_builtin("quit")

    assert session._handle_builtin("unknown") is False
    assert session._handle_builtin(">") is True
    assert session.pop_repl_mode()


def test_repl_help_has_summary_and_command_levels(capsys):
    ansi_pattern = re.compile(r"\x1b\[[0-9;]*m")
    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "args": [{
                "key": "global_option",
                "option": "--global",
            }],
            "deploy": {
                "help": "Deploy the application",
                "args": [{
                    "key": "environment",
                    "option": "--environment",
                    "help": "Target environment",
                }],
                "status": {
                    "help": "Show deployment status",
                    "args": [{
                        "key": "verbose",
                        "option": "--verbose",
                        "is_flag": True,
                    }],
                },
            },
            "internal": {
                "help": "Internal command",
                "visibility": "hidden",
            },
        },
    })
    assert cli_def is not None
    session = CliSession(cli_def)

    assert session._handle_builtin("help")
    summary = capsys.readouterr().out
    assert "\x1b[" in summary
    plain_summary = ansi_pattern.sub("", summary)
    assert "Commands:" in plain_summary
    assert "deploy  Deploy the application" in plain_summary
    assert "internal" not in plain_summary
    assert "global_option" not in plain_summary

    assert session._handle_builtin("help deploy")
    command_help = capsys.readouterr().out
    assert "--environment" in command_help
    assert "Target environment" in command_help
    assert "status" in command_help

    assert session._handle_builtin("help deploy status")
    subcommand_help = capsys.readouterr().out
    assert "--verbose" in subcommand_help
    assert "Show deployment status" not in subcommand_help

    assert session._handle_builtin("help missing")
    assert "Unknown command: missing" in capsys.readouterr().out

    assert session._handle_builtin("help internal")
    assert "Unknown command: internal" in capsys.readouterr().out


def test_repl_completion_suggests_commands_options_and_subcommands():
    pytest.importorskip("prompt_toolkit")
    from prompt_toolkit.document import Document

    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "args": [{
                "key": "global_option",
                "option": "--global",
                "help": "Global option",
            }],
            "deploy": {
                "help": "Deploy the application",
                "args": [{
                    "key": "environment",
                    "option": "--environment",
                    "aliases": ["-e"],
                    "help": "Target environment",
                }, {
                    "key": "recursive",
                    "option": "--recursive",
                    "aliases": ["-r"],
                    "is_flag": True,
                }, {
                    "key": "include",
                    "option": "--include",
                    "aliases": ["-i"],
                    "action": "append",
                }],
                "status": {
                    "help": "Show deployment status",
                    "args": [{
                        "key": "verbose",
                        "option": "--verbose",
                        "is_flag": True,
                    }],
                },
            },
            "internal": {
                "visibility": "hidden",
            },
        },
    })
    assert cli_def is not None
    session = CliSession(cli_def)
    completer = CliReplCompleter(session)

    root = {
        text: meta
        for text, meta in session._completion_candidates([])
    }
    assert root["deploy"] == "Deploy the application"
    assert root["help"] == "Show command help"
    assert root["--global"] == "Global option"
    assert "internal" not in root

    deploy = dict(session._completion_candidates(["deploy"]))
    assert deploy["status"] == "Show deployment status"
    assert deploy["--environment"] == "Target environment"
    assert deploy["-e"] == "Target environment"
    assert "--recursive" in deploy
    assert "--include" in deploy

    after_flag = dict(session._completion_candidates(
        ["deploy", "--recursive"]
    ))
    assert "--recursive" not in after_flag
    assert "-r" not in after_flag
    assert "--include" in after_flag

    after_alias = dict(session._completion_candidates(
        ["deploy", "-r"]
    ))
    assert "--recursive" not in after_alias
    assert "-r" not in after_alias

    after_inline_value = dict(session._completion_candidates(
        ["deploy", "--environment=production"]
    ))
    assert "--environment" not in after_inline_value
    assert "-e" not in after_inline_value

    after_append = dict(session._completion_candidates(
        ["deploy", "--include", "first"]
    ))
    assert "--include" in after_append
    assert "-i" in after_append

    help_deploy = dict(session._completion_candidates(["help", "deploy"]))
    assert help_deploy["status"] == "Show deployment status"

    completions = list(completer.get_completions(
        Document("deploy st"),
        complete_event=None,
    ))
    assert [completion.text for completion in completions] == ["status"]
    assert completions[0].start_position == -2

    session.push_repl_mode("eval", lambda _, line: True)
    assert list(completer.get_completions(
        Document("len("),
        complete_event=None,
    )) == []


def test_repl_completion_uses_path_spec_type(tmp_path, monkeypatch):
    pytest.importorskip("prompt_toolkit")
    from prompt_toolkit.document import Document

    (tmp_path / "input.txt").write_text("data", encoding="utf-8")
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "nested.txt").write_text("data", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "load": {
                "args": [{
                    "key": "file",
                    "option": "--file",
                    "spec_type": "file_path",
                }, {
                    "key": "directory",
                    "option": "--directory",
                    "spec_type": "directory_path",
                }, {
                    "key": "path",
                    "spec_type": "any_path",
                }, {
                    "key": "recursive",
                    "option": "--recursive",
                    "is_flag": True,
                }],
            },
        },
        "spec_types": {
            "file_path": {
                "base_type": "posix_path",
                "exists": True,
                "kind": "file",
                "suffixes": [".txt"],
            },
            "directory_path": {
                "base_type": "posix_path",
                "exists": True,
                "kind": "directory",
            },
            "any_path": {
                "base_type": "posix_path",
                "exists": True,
            },
        },
    })
    assert cli_def is not None
    completer = CliReplCompleter(CliSession(cli_def))

    command_completions = {
        completion.text
        for completion in completer.get_completions(
            Document("load "),
            complete_event=None,
        )
    }
    assert {"--file", "--directory"} <= command_completions

    option_prefix_completions = {
        completion.text
        for completion in completer.get_completions(
            Document("load -"),
            complete_event=None,
        )
    }
    assert {"--file", "--directory"} <= option_prefix_completions

    file_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("load --file "),
            complete_event=None,
        )
    }
    assert "input.txt" in file_names
    assert "folder/" in file_names
    assert all(name == "folder/" or name.endswith(".txt") for name in file_names)

    directory_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("load --directory "),
            complete_event=None,
        )
    }
    assert directory_names == {"folder/"}

    nested_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("load --file folder/ne"),
            complete_event=None,
        )
    }
    assert nested_names == {"nested.txt"}

    any_path_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("load in"),
            complete_event=None,
        )
    }
    assert any_path_names == {"input.txt"}

    after_flag_path_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("load --recursive "),
            complete_event=None,
        )
    }
    assert {"input.txt", "folder/"} <= after_flag_path_names

    after_flag_prefix_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("load --recursive f"),
            complete_event=None,
        )
    }
    assert after_flag_prefix_names == {"folder/"}


def test_repl_custom_spec_type_completer():
    pytest.importorskip("prompt_toolkit")
    from prompt_toolkit.document import Document
    from prompt_toolkit.formatted_text import to_formatted_text, fragment_list_to_text

    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "search": {
                "args": [{
                    "key": "kind",
                    "option": "--kind",
                    "spec_type": "search_kind",
                }, {
                    "key": "target",
                    "spec_type": "term",
                }],
            },
        },
        "spec_types": {
            "search_kind": {"choices": ["source", "test"]},
            "term": {"regex_pattern": ".+"},
        },
    })
    assert cli_def is not None
    contexts = []

    def complete_kind(context):
        contexts.append(context)
        return [
            ("source", "Application source"),
            "test",
        ]

    session = CliSession(cli_def)
    session.register_spec_type_completer("search_kind", complete_kind)
    session.register_spec_type_completer(
        "term",
        lambda context: ["alpha", "beta"],
    )
    completer = CliReplCompleter(session)

    option_completions = list(completer.get_completions(
        Document("search --kind s"),
        complete_event=None,
    ))
    assert [completion.text for completion in option_completions] == ["ource"]
    assert fragment_list_to_text(
        to_formatted_text(option_completions[0].display_meta)
    ) == "Application source"
    assert contexts[0].argument.key == "kind"
    assert contexts[0].spec_type.key == "search_kind"
    assert contexts[0].prefix == "s"

    inline_completions = list(completer.get_completions(
        Document("search --kind=t"),
        complete_event=None,
    ))
    assert [completion.text for completion in inline_completions] == ["est"]

    positional_completions = list(completer.get_completions(
        Document("search a"),
        complete_event=None,
    ))
    assert [completion.text for completion in positional_completions] == ["lpha"]

    with pytest.raises(ValueError, match="non-empty"):
        session.register_spec_type_completer("", complete_kind)
    with pytest.raises(TypeError, match="callable"):
        session.register_spec_type_completer("bad", None)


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
    assert all("\x1b[" in prompt for prompt in prompts)
    assert "eval>>" in prompts[2]
    output = capsys.readouterr().out
    assert "-> out[0]" in output
    assert "\n1\n" in output
