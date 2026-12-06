import re

import pytest

from cli_def.core.models import ResolvedCommandDef
from cli_def.core.parser import CliArgumentParser, CliDefParser, ParamsView
from cli_def.core.resolver import CliDefResolver
from cli_def.ops import CliDefDumper
from cli_def.runtime import CliHandlerResult, CliRunner


def parse(source, argv):
    raw = CliDefParser().parse_from_toml_text(source)
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    return CliArgumentParser().parse(resolved, argv)


def test_params_view_is_a_read_only_shallow_snapshot():
    values = {"name": "Ada", "items": "value", "file-name": "test", "tags": []}
    params = ParamsView(values)
    values["name"] = "changed"

    assert params.name == params["name"] == "Ada"
    assert params["items"] == "value"
    assert callable(params.items)
    assert params["file-name"] == "test"
    assert params.get("missing", 42) == 42
    assert dict(params) == {
        "name": "Ada", "items": "value", "file-name": "test", "tags": []
    }
    with pytest.raises(KeyError):
        _ = params["missing"]
    with pytest.raises(AttributeError):
        _ = params.missing
    with pytest.raises(TypeError):
        params["name"] = "other"  # type: ignore[index]
    with pytest.raises(AttributeError):
        setattr(params, "name", "other")
    with pytest.raises(AttributeError):
        setattr(params, "_values", {})
    with pytest.raises(AttributeError):
        delattr(params, "_values")
    values["tags"].append("kept")
    assert params["tags"] == ["kept"]


def test_native_parser_selects_command_and_preserves_values():
    parsed = parse(
        """
[cli]
key = "Demo"

[cli.run]
args = [
  {key = "target", type = "str"},
  {key = "mode", option = "--mode", default = "safe", choices = ["safe", "fast"]},
  {key = "verbose", option = "-v", is_flag = true},
  {key = "exclude", option = "--exclude", mult = "1", action = "append"},
]
bind = {target = "fixed"}
""",
        ["run", "--mode", "fast", "-v", "--exclude", "one",
         "--exclude", "two", "--unknown"],
    )

    assert parsed.ok
    assert parsed.command is not None
    assert parsed.command.defpath == "/Demo/run"
    assert isinstance(parsed.params, ParamsView)
    assert parsed.params.mode == "fast"
    assert parsed.params == {
        "target": "fixed",
        "mode": "fast",
        "verbose": True,
        "exclude": ["one", "two"],
    }
    assert parsed.extra_args == ["--unknown"]


def test_native_parser_reports_required_argument_and_invalid_choice():
    missing = parse(
        """
[cli]
key = "Demo"
args = [{key = "target"}]
""",
        [],
    )
    invalid = parse(
        """
[cli]
key = "Demo"
args = [{key = "color", option = "--color", choices = ["red", "blue"]}]
""",
        ["--color", "green"],
    )

    assert [error.code for error in missing.errors] == [
        "E_POSITIONAL_REQUIRED"
    ]
    assert [error.code for error in invalid.errors] == [
        "E_INVALID_CHOICE"
    ]


def test_native_parser_supports_subcommand_aliases_and_option_equals():
    parsed = parse(
        """
[cli]
key = "Demo"

[cli.release]
aliases = ["rel"]

[cli.release.publish]
args = [{key = "tag", option = "--tag"}]
""",
        ["rel", "publish", "--tag=v1"],
    )

    assert parsed.ok
    assert parsed.command is not None
    assert parsed.command.defpath == "/Demo/release/publish"
    assert parsed.params["tag"] == "v1"


def test_native_backend_dispatches_and_rejects_before_handler(capsys):
    raw = CliDefParser().parse_from_toml_text(
        """
[cli]
key = "Demo"

[cli.run]
args = [{key = "target"}]
"""
    )
    assert raw is not None
    events = []
    runner = CliRunner(
        raw,
        fallback_handler=lambda event: events.append(event) or CliHandlerResult.make_result(
            event, data=event.params
        ),
        default_backend="native",
    )

    result = runner.run(["run", "file.txt", "--forwarded"])

    assert result.exit_code == 0
    assert result.results[0].data == {"target": "file.txt"}
    assert events[0].extra_args == ["--forwarded"]

    result = runner.run(["run"])

    assert result.exit_code == 2
    assert result.results == []
    assert len(events) == 1
    assert "Missing required argument: target" in capsys.readouterr().err


def test_native_help_selects_subcommands_and_leaf_arguments(capsys):
    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Demo",
            "args": [{"key": "global", "option": "--global"}],
            "deploy": {
                "aliases": ["g"],
                "args": [{"key": "group_opt", "option": "--group-opt"}],
                "nested": {
                    "help": "Nested group",
                    "leaf": {
                        "help": "Leaf command",
                        "args": [
                            {"key": "target", "help": "Target name"},
                            {"key": "mode", "option": "--mode", "aliases": ["-m"],
                             "choices": ["fast", "slow"], "help": "Mode choice"},
                            {"key": "fixed", "option": "--fixed"},
                        ],
                        "bind": {"fixed": "value"},
                    },
                    "other": {"help": "Other command"},
                    "secret": {"visibility": "hidden", "help": "Hidden command"},
                },
                "sibling": {"help": "Sibling command"},
            },
            "unrelated": {"help": "Unrelated command"},
        },
    })
    assert raw is not None
    runner = CliRunner(raw, default_backend="native")

    assert runner.run(["g", "--help"]).exit_code == 0
    group_help = capsys.readouterr().out
    assert "nested" in group_help and "Nested group" in group_help
    assert "sibling" in group_help
    assert "leaf" not in group_help and "--group-opt" not in group_help
    assert "unrelated" not in group_help

    assert runner.run(["deploy", "nested", "-h"]).exit_code == 0
    nested_help = capsys.readouterr().out
    assert "leaf" in nested_help and "other" in nested_help
    assert "secret" not in nested_help and "sibling" not in nested_help
    assert "--mode" not in nested_help

    assert runner.run(["deploy", "nested", "leaf", "--help"]).exit_code == 0
    leaf_help = capsys.readouterr().out
    assert "target" in leaf_help and "Target name" in leaf_help
    assert "--mode" in leaf_help and "-m" in leaf_help
    assert "fast" in leaf_help and "slow" in leaf_help
    assert "--fixed" in leaf_help and "fixed: value" in leaf_help
    assert "--global" not in leaf_help and "--group-opt" not in leaf_help
    assert "other" not in leaf_help and "secret" not in leaf_help


def test_native_help_for_hidden_leaf_and_root_without_commands(capsys):
    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Demo",
            "hidden": {
                "visibility": "hidden",
                "args": [{"key": "token", "option": "--token"}],
            },
        },
    })
    assert raw is not None
    runner = CliRunner(raw, default_backend="native")
    assert runner.run(["hidden", "--help"]).exit_code == 0
    assert "--token" in capsys.readouterr().out

    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Single",
            "args": [{"key": "path", "help": "Input path"},
                     {"key": "quiet", "option": "--quiet", "is_flag": True}],
        },
    })
    assert raw is not None
    runner = CliRunner(raw, default_backend="native")
    assert runner.run(["--help"]).exit_code == 0
    output = capsys.readouterr().out
    assert "Input path" in output and "--quiet" in output


def test_usage_from_selected_node_respects_multiplicity_and_bound_values():
    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Demo",
            "deploy": {
                "leaf": {
                    "args": [
                        {"key": "target"},
                        {"key": "optional", "mult": "?"},
                        {"key": "verbose", "option": "--verbose", "is_flag": True},
                        {"key": "file_name", "option": "--file", "mult": "?"},
                        {"key": "mode", "option": "--mode", "choices": ["fast", "slow"]},
                        {"key": "pair", "option": "--pair", "mult": "2"},
                        {"key": "extra", "mult": "*"},
                        {"key": "fixed", "option": "--fixed"},
                    ],
                    "bind": {"fixed": "value"},
                },
            },
        },
    })
    assert raw is not None
    node = CliDefResolver().resolve(raw).find_by_defpath("/Demo/deploy/leaf")
    assert isinstance(node, ResolvedCommandDef)
    assert CliDefDumper.format_usage(node) == (
        "usage: Demo deploy leaf [-h] [--verbose] [--file [FILE_NAME]] "
        "[--mode {fast,slow}] [--pair PAIR PAIR] target [optional] [extra ...]"
    )
    colored = CliDefDumper.format_usage(node, color=True)
    assert "\x1b[" in colored
    assert re.sub(r"\x1b\[[0-9;]*m", "", colored) == CliDefDumper.format_usage(node)
    assert isinstance(node.parent, ResolvedCommandDef)
    with pytest.raises(ValueError, match="leaf command"):
        CliDefDumper.format_usage(node.parent)


def test_usage_for_forwarding_command_omits_automatic_help():
    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Demo",
            "plugin": {
                "add_help": False,
                "args": [{"key": "value", "mult": "+"}],
            },
        },
    })
    assert raw is not None
    node = CliDefResolver().resolve(raw).find_by_defpath("/Demo/plugin")
    assert isinstance(node, ResolvedCommandDef)
    assert CliDefDumper.format_usage(node) == "usage: Demo plugin value [value ...]"


def test_usage_formats_bounded_and_unbounded_value_counts():
    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Demo",
            "args": [
                {"key": "range", "option": "--range", "mult": "2..4"},
                {"key": "many", "option": "--many", "mult": "2..*"},
                {"key": "all", "option": "--all", "mult": "*"},
                {"key": "literal", "option": "--literal", "mult": 0},
            ],
        },
    })
    assert raw is not None
    node = CliDefResolver().resolve(raw)
    assert CliDefDumper.format_usage(node) == (
        "usage: Demo [-h] [--range RANGE RANGE [RANGE] [RANGE]] "
        "[--many MANY MANY [MANY ...]] [--all [ALL ...]] [--literal]"
    )
