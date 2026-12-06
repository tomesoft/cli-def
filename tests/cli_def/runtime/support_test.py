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
    ParamsView,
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
    store.add(result, input_line="demo")

    assert store.last() is result
    assert store.get(0) is result
    assert store.len() == 1
    assert store.all() == [result]
    assert store.all_inputs() == ["demo"]
    assert store.journal_records()[0]["input"] == "demo"
    assert store.all_data()[0]["kind"] == "FAILED"

    view = ResultView(result)
    assert view["answer"] == 42
    assert view.answer == 42
    assert "answer" in dir(view)
    assert list(view.keys()) == ["answer"]
    assert list(view.values()) == [42]
    assert list(view.items()) == [("answer", 42)]
    assert view.get("answer") == 42
    assert view.get("missing", 0) == 0
    with pytest.raises(AttributeError):
        view.missing
    assert repr(view) == "{'answer': 42}"
    assert len(view) == 1
    assert bool(view)
    assert list(view) == ["answer"]
    assert "answer" in view

    sequence_view = ResultView(
        CliHandlerResult(defpath="/Demo", data=[1, 2])
    )
    with pytest.raises(TypeError, match="not a mapping"):
        sequence_view.keys()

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
    assert make_runtime_context(ParamsView(vars(args)), default) == ctx

    setup_logging(CliRuntimeContext(debug=True))
    assert get_logging_level() == logging.DEBUG
    assert get_logging_level_name() == "DEBUG"

    setup_logging(CliRuntimeContext(verbose=True))
    assert get_logging_level() == logging.INFO

    setup_logging(CliRuntimeContext())
    assert get_logging_level() == logging.WARNING


def test_early_parse_returns_params_view_without_changing_remaining_args():
    cli_def = CliDefParser().parse_from_toml_text(
        """
[cli]
key = "Demo"
[cli._early]
args = [
  {key = "backend", option = "--backend", choices = ["argparse", "native"]},
  {key = "verbose", option = "--verbose", is_flag = true},
]
"""
    )
    assert cli_def is not None
    runner = CliRunner(cli_def, handle_early_parse=True)

    parsed = runner._early_parse(
        ["--backend", "native", "run", "--verbose", "value"]
    )

    assert isinstance(parsed.params, ParamsView)
    assert parsed.params.backend == "native"
    assert parsed.params.verbose is True
    assert parsed.extra_args == ["run", "value"]
    assert runner._make_context(parsed.params).backend == "native"


@pytest.mark.parametrize(
    ("argv", "expected_remaining", "help_requested"),
    [
        (["-vd", "--verb", "run"], ["-vd", "--verb", "run"], False),
        (["run", "--help", "--verbose"], ["run", "--help"], True),
        (["-h", "run"], ["-h", "run"], True),
        (["run", "--", "--verbose", "--help"],
         ["run", "--", "--verbose", "--help"], False),
    ],
)
def test_native_early_preserves_unknown_help_and_delimiter(
        argv, expected_remaining, help_requested):
    from cli_def.script.common import load_builtin_cli_def

    cli_def = load_builtin_cli_def()
    assert cli_def is not None
    result = CliRunner(cli_def, handle_early_parse=True)._early_parse(argv)

    assert result.ok
    assert result.extra_args == expected_remaining
    assert result.help_requested is help_requested
    assert result.params.verbose is ("--verbose" in argv and "--" not in argv)


@pytest.mark.parametrize("argv", [
    ["--backend"], ["--backend", "invalid"], ["--backend=invalid"],
    ["--verbose=true"],
])
def test_native_early_rejects_invalid_options_without_dispatch(argv, capsys):
    from cli_def.script.common import load_builtin_cli_def

    cli_def = load_builtin_cli_def()
    assert cli_def is not None
    events = []
    runner = CliRunner(cli_def, handle_early_parse=True, fallback_handler=events.append)

    with pytest.raises(SystemExit) as exc:
        runner.run(argv)

    assert exc.value.code == 2
    assert "error:" in capsys.readouterr().err
    assert events == []


def test_native_early_supports_dest_and_repeatable_options():
    cli_def = CliDefParser().parse_from_toml_text(
        """
[cli]
key = "Demo"
[cli._early]
args = [
  {key = "mode", option = "--mode", dest = "chosen", default = "safe"},
  {key = "tags", option = "--tag", mult = "1", action = "append"},
]
"""
    )
    assert cli_def is not None
    runner = CliRunner(cli_def, handle_early_parse=True)
    parsed = runner._early_parse(
        ["--mode=fast", "run", "--tag", "one", "--tag", "two"]
    )

    assert parsed.ok
    assert dict(parsed.params) == {"chosen": "fast", "tags": ["one", "two"]}
    assert parsed.extra_args == ["run"]


def test_native_early_does_not_mutate_repeatable_option_default():
    cli_def = CliDefParser().parse_from_toml_text(
        """
[cli]
key = "Demo"
[cli._early]
args = [{key = "tag", option = "--tag", mult = "1", action = "append", default = ["initial"]}]
"""
    )
    assert cli_def is not None
    runner = CliRunner(cli_def, handle_early_parse=True)

    assert runner._early_parse(["--tag", "one"]).params.tag == ["initial", "one"]
    assert runner._early_parse([]).params.tag == ["initial"]


def test_native_early_boolean_action_defaults():
    cli_def = CliDefParser().parse_from_toml_text(
        """
[cli]
key = "Demo"
[cli._early]
args = [
  {key = "enabled", option = "--disable", is_flag = true, action = "store_false"},
  {key = "active", option = "--activate", is_flag = true, action = "store_true", default = true},
]
"""
    )
    assert cli_def is not None
    runner = CliRunner(cli_def, handle_early_parse=True)

    assert dict(runner._early_parse([]).params) == {"enabled": True, "active": False}
    assert dict(runner._early_parse(["--disable", "--activate"]).params) == {
        "enabled": False, "active": True,
    }


def test_native_early_rejects_unsupported_actions(capsys):
    cli_def = CliDefParser().parse_from_toml_text(
        """
[cli]
key = "Demo"
[cli._early]
args = [{key = "verbose", option = "-v", is_flag = true, action = "count"}]
"""
    )
    assert cli_def is not None
    runner = CliRunner(cli_def, handle_early_parse=True)

    with pytest.raises(SystemExit) as exc:
        runner.run(["-v"])
    assert exc.value.code == 2
    assert "Unsupported early argument action 'count'" in capsys.readouterr().err


@pytest.mark.parametrize("backend", ["argparse", "native"])
@pytest.mark.parametrize(("forwarded", "help_requested"), [
    (["child", "--help"], True),
    (["child", "--", "--help", "--backend", "invalid"], False),
])
def test_early_help_intent_preserves_forwarding(backend, forwarded, help_requested):
    cli_def = CliDefParser().parse_from_toml_text(
        """
[cli]
key = "Demo"
[cli._early]
args = [{key = "backend", option = "--backend", choices = ["argparse", "native"]}]
[cli.plugin]
add_help = false
"""
    )
    assert cli_def is not None
    events = []
    runner = CliRunner(cli_def, handle_early_parse=True, fallback_handler=events.append)

    assert runner.run(["--backend", backend, "plugin", *forwarded]).exit_code == 0
    expected_tail = ["--help"] if help_requested else ["--help", "--backend", "invalid"]
    assert events[0].extra_args[-len(expected_tail):] == expected_tail
    assert events[0].ctx is not None
    assert events[0].ctx.help_requested is help_requested
    assert events[0].ctx.backend == backend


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
        session._handle_builtin(":exit")
    with pytest.raises(EOFError):
        session._handle_builtin(":quit")

    assert session._handle_builtin("unknown") is False
    assert session._handle_builtin("help") is True
    assert session._handle_builtin("save") is False
    assert session._handle_builtin("load custom.toml") is False
    assert session._handle_builtin(":unknown") is True
    assert session._handle_builtin(":eval") is True
    assert session.pop_repl_mode()
    assert session._handle_builtin(">") is True
    assert session.pop_repl_mode()
    assert session._handle_builtin("> len(out)") is True

    with pytest.raises(EOFError):
        session._handle_builtin("exit")

    colliding_cli = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "show": {"aliases": ["help"]},
            "exit": {},
        },
    })
    assert colliding_cli is not None
    colliding_session = CliSession(colliding_cli)
    assert colliding_session._handle_builtin("help") is False
    assert colliding_session._handle_builtin("h") is False
    assert colliding_session._handle_builtin("exit") is False
    with pytest.raises(EOFError):
        colliding_session._handle_builtin(":exit")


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

    assert session._handle_builtin(":help")
    summary = capsys.readouterr().out
    assert "\x1b[" in summary
    plain_summary = ansi_pattern.sub("", summary)
    assert "Commands:" in plain_summary
    assert "deploy  Deploy the application" in plain_summary
    assert "internal" not in plain_summary
    assert "global_option" not in plain_summary

    runner = CliRunner(cli_def, default_backend="native")
    assert runner.run(["--help"]).exit_code == 0
    assert capsys.readouterr().out == summary

    assert runner.run(["deploy", "--help"]).exit_code == 0
    deploy_summary = capsys.readouterr().out
    assert "status" in deploy_summary
    assert "--environment" not in deploy_summary

    assert session._handle_builtin(":help deploy")
    command_help = capsys.readouterr().out
    assert "--environment" in command_help
    assert "Target environment" in command_help
    assert "status" in command_help

    assert session._handle_builtin(":help deploy status")
    subcommand_help = capsys.readouterr().out
    assert "--verbose" in subcommand_help
    assert "Show deployment status" not in subcommand_help

    assert session._handle_builtin(":help missing")
    assert "Unknown command: missing" in capsys.readouterr().out

    assert session._handle_builtin(":help internal")
    assert "Unknown command: internal" in capsys.readouterr().out


def test_native_help_lists_only_active_early_options(capsys):
    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "_early": {"args": [
                {"key": "mode", "option": "--mode", "aliases": ["-m"],
                 "choices": ["fast", "slow"], "help": "Select mode"},
                {"key": "level", "option": "--level"},
                {"key": "early_input"},
            ]},
            "run": {"help": "Run the command"},
        },
    })
    assert cli_def is not None
    runner = CliRunner(cli_def, default_backend="native")
    assert runner.run(["--help"]).exit_code == 0
    assert "Early options:" not in capsys.readouterr().out

    runner = CliRunner(cli_def, default_backend="native", handle_early_parse=True)
    assert runner.run(["value", "--help"]).exit_code == 0
    output = capsys.readouterr().out
    assert "Early options:" in output
    assert "--mode, -m <mode>" in output
    assert "--level [<level>]" in output
    assert "Select mode" in output
    assert "fast, slow" in output
    assert "early_input" not in output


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
    assert root[":help"] == "Show command help"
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

    help_deploy = dict(session._completion_candidates([":help", "deploy"]))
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

    eval_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("le"),
            complete_event=None,
        )
    }
    assert "len" in eval_names
    assert "len(" not in eval_names

    session.pop_repl_mode()
    session.push_repl_mode("custom", lambda _, line: True)
    assert list(completer.get_completions(
        Document("le"),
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


def test_repl_eval_completion_uses_result_values():
    pytest.importorskip("prompt_toolkit")
    from prompt_toolkit.document import Document

    session = CliSession(load_minimum())
    session.result_store.add(CliHandlerResult(
        defpath="/MinimumCLI",
        data={
            "alpha": {"count": 2},
            "beta": 1,
        },
    ))
    session.push_repl_mode("eval", lambda _, line: True)
    completer = CliReplCompleter(session)

    key_completions = {
        completion.display_text: completion.text
        for completion in completer.get_completions(
            Document('_["al'),
            complete_event=None,
        )
    }
    assert key_completions == {"'alpha'": 'pha"]'}

    nested_attributes = {
        completion.display_text
        for completion in completer.get_completions(
            Document('_["alpha"].ke'),
            complete_event=None,
        )
    }
    assert "keys" in nested_attributes

    result_attributes = {
        completion.display_text: completion.text
        for completion in completer.get_completions(
            Document("out[0].al"),
            complete_event=None,
        )
    }
    assert result_attributes == {"alpha": "pha"}
    assert session._repl_eval_expression("out[0].alpha") == {"count": 2}

    result_fields = {
        completion.display_text: completion.text
        for completion in completer.get_completions(
            Document("out[0]"),
            complete_event=None,
        )
    }
    assert result_fields == {
        "alpha": ".alpha",
        "beta": ".beta",
        "get": ".get",
        "items": ".items",
        "keys": ".keys",
        "values": ".values",
    }

    nested_result_fields = {
        completion.display_text: completion.text
        for completion in completer.get_completions(
            Document("list(_."),
            complete_event=None,
        )
    }
    assert nested_result_fields == {
        "alpha": "alpha",
        "beta": "beta",
        "data": "data",
        "get": "get",
        "items": "items",
        "keys": "keys",
        "values": "values",
    }

    nested_result_target = {
        completion.display_text
        for completion in completer.get_completions(
            Document("list(_"),
            complete_event=None,
        )
    }
    assert nested_result_target >= {"alpha", "keys"}

    list_attributes = {
        completion.display_text
        for completion in completer.get_completions(
            Document("out[0].__iter"),
            complete_event=None,
        )
    }
    assert "__iter__" in list_attributes

    filtered_root = {
        completion.display_text
        for completion in completer.get_completions(
            Document("raw_"),
            complete_event=None,
        )
    }
    assert filtered_root == {"raw_out"}

    conversion_names = {
        completion.display_text
        for completion in completer.get_completions(
            Document("l"),
            complete_event=None,
        )
    }
    assert "list" in conversion_names
    assert conversion_names >= {"len", "list"}
    assert session._repl_eval_expression("list(_.keys())") == ["alpha", "beta"]
    assert session._repl_eval_expression("set(_.keys())") == {"alpha", "beta"}
    assert session._repl_eval_expression("dict(_)") == {
        "alpha": {"count": 2},
        "beta": 1,
    }
    assert session._repl_eval_expression("tuple(_.keys())") == ("alpha", "beta")
    assert session._repl_eval_expression("all([True, 1])") is True
    assert session._repl_eval_expression("list(enumerate(range(2)))") == [
        (0, 0),
        (1, 1),
    ]

    session._eval_mode("str(list(_.keys()))")
    assert session.result_store.last().data == "['alpha', 'beta']"
    assert session._repl_eval_expression("in[-1]") == "str(list(_.keys()))"
    assert session._repl_eval_expression("In[-1]") == "str(list(_.keys()))"

    session._store_eval_result(3)
    assert session._repl_eval_expression("_ + 1") == 4
    assert session._repl_eval_expression("int(_) + 1") == 4
    assert session._repl_eval_expression("out[-1] + 1") == 4
    assert session._repl_eval_expression("int(out[-1]) + 1") == 4

    before_reference_eval = session.result_store.len()
    session._eval_mode("_")
    session._eval_mode("out[0]")
    session._eval_mode('_["alpha"]')
    assert session.result_store.len() == before_reference_eval

    before_failed_eval = session.result_store.len()
    session._eval_mode("missing_name")
    assert session.result_store.len() == before_failed_eval


def test_repl_journal_records_inputs_and_saves_jsonl(
        tmp_path, monkeypatch, capsys):
    from pathlib import Path
    import json

    monkeypatch.chdir(tmp_path)
    session = CliSession(load_minimum())
    session.result_store.add(
        CliHandlerResult(
            defpath="/MinimumCLI",
            data={Path("example.toml"): "value"},
        ),
        input_line="scan .",
    )
    session._store_eval_result({"count": 1}, input_line="dict(count=1)")

    assert session._repl_eval_expression("in[0]") == "scan ."
    assert session._repl_eval_expression("in[1]") == "dict(count=1)"

    assert session._handle_builtin(":save")
    default_path = tmp_path / "repl-journal.jsonl"
    records = [
        json.loads(line)
        for line in default_path.read_text(encoding="utf-8").splitlines()
    ]
    assert records[0] == {
        "index": 0,
        "input": "scan .",
        "defpath": "/MinimumCLI",
        "kind": "OK",
        "data": {"example.toml": "value"},
        "message": None,
    }
    assert records[1]["input"] == "dict(count=1)"
    assert records[1]["data"] == {"count": 1}
    assert "[saved] repl-journal.jsonl" in capsys.readouterr().out

    custom_path = tmp_path / "custom journal.jsonl"
    assert session._handle_builtin(f':save "{custom_path}"')
    assert custom_path.exists()

    assert session._handle_builtin(":save one two")
    assert "Usage: save [path]" in capsys.readouterr().out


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


def test_session_uses_runtime_context_after_reload(tmp_path):
    source = '[cli]\nkey = "Example"\nargs = [{key = "name"}]\n'
    cli_def = CliDefParser().parse_from_toml_text(source)
    assert cli_def is not None
    cli_file = tmp_path / "example.toml"
    cli_file.write_text(source, encoding="utf-8")
    ctx = CliRuntimeContext(backend="native", lang="ja", extra={"origin": "test"})
    events = []
    session = CliSession(cli_def, ctx=ctx, fallback_handler=events.append)

    for reload in (
        lambda: True,
        lambda: session.reload_from_text(source),
        lambda: session.reload_from_file(str(cli_file)),
    ):
        assert reload()
        assert session.execute_line("Ada").exit_code == 0
        assert session.runner.backend == "native"
        assert events[-1].ctx is ctx


def test_native_session_does_not_store_parse_errors_or_help(capsys):
    source = '[cli]\nkey = "Example"\n[cli.greet]\nargs = [{key = "name"}]\n'
    cli_def = CliDefParser().parse_from_toml_text(source)
    assert cli_def is not None
    events = []
    session = CliSession(
        cli_def,
        ctx=CliRuntimeContext(backend="native"),
        fallback_handler=events.append,
    )

    assert session.execute_line("greet").exit_code == 2
    assert "Missing required argument" in capsys.readouterr().err
    help_result = session.execute_line("greet --help")
    assert help_result.exit_code == 0
    assert help_result.results == []
    assert events == []
    assert session.result_store.all_data() == []
    assert session.result_store.journal_records() == []


def test_repl_runs_command_and_exposes_results_to_eval(monkeypatch, capsys):
    from pathlib import Path

    path = Path(__file__).parent.parent.parent / "data" / "cli_def_command.toml"
    cli_def = CliDefParser().parse_from_toml(path)
    assert cli_def is not None
    inputs = iter(["command1", ">", "len(out)", "", ":exit"])
    prompts = []

    def read_line(prompt):
        prompts.append(prompt)
        return next(inputs)

    monkeypatch.setattr("builtins.input", read_line)
    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)
    session = CliSession(cli_def, fallback_handler=lambda event: {"ok": True})

    session.repl()

    assert session.result_store.len() == 2
    assert session.result_store.get(0).data == {"ok": True}
    assert session.result_store.last().data == 1
    assert all("\x1b[" in prompt for prompt in prompts)
    assert "eval>>" in prompts[2]
    output = capsys.readouterr().out
    assert "-> out[0]" in output
    assert "\n1\n" in output
    assert "-> out[1]" in output
