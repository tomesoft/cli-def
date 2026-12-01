# tests/cli_def/argparse_guilder_test.py
import pytest
from pytest import fixture
from pathlib import Path
import argparse

from cli_def import (
    CliDefParser,
)
from cli_def.core.models import (
    ResolvedArgumentDef
)
from cli_def.core.models import ResolvedCliDef
from cli_def.core.resolver import CliDefResolver
from cli_def.backend.argparse import ArgparseBuilder

def data_path() -> Path:
    return Path(__file__).parent.parent.parent / "data"

@fixture
def minimum_cli_def_path():
    return data_path() / "cli_def_minimum.toml"

@fixture
def hello_world_cli_def_path():
    return data_path() / "cli_def_hello_world.toml"
    
@fixture
def simple_cli_def_path():
    return data_path() / "cli_def_simple.toml"

@fixture
def command_cli_def_path():
    return data_path() / "cli_def_command.toml"

@fixture
def command_w_template_cli_def_path():
    return data_path() / "cli_def_command_w_template.toml"

@fixture
def subcommand_cli_def_path():
    return data_path() / "cli_def_subcommand.toml"

@fixture
def subcommand_w_template_cli_def_path():
    return data_path() / "cli_def_subcommand_w_template.toml"

# def sample_cli_definition_path() -> str:
#     #return Path.relative_to(Path.cwd(), "resource/test.toml")
#     return "resources/test.toml"
def prepare_cli_def(path: Path) -> ResolvedCliDef:
    parser = CliDefParser()
    cliDef = parser.parse_from_toml(path)
    assert cliDef is not None
    resolvedCliDef = CliDefResolver().resolve(cliDef)
    return resolvedCliDef

def test_argparse_builder_hello_world(hello_world_cli_def_path):
    cliDef = prepare_cli_def(hello_world_cli_def_path)
    assert cliDef is not None
    builder = ArgparseBuilder()
    arg_parser = builder.build(cliDef)

    parsed = arg_parser.parse_args(["John"])
    assert "John" in parsed.your_name


def test_argparse_builder_repeatable_option_action():
    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "tool",
            "run": {
                "args": [{
                    "key": "exclude",
                    "option": "--exclude",
                    "mult": "1",
                    "type": "str",
                    "action": "append",
                }],
            },
        },
    })
    resolved = CliDefResolver().resolve(cli_def)
    parser = ArgparseBuilder().build(resolved)

    parsed = parser.parse_args(["run", "--exclude", "one", "--exclude", "two"])

    assert parsed.exclude == ["one", "two"]


@pytest.mark.parametrize("standalone", [False, True])
@pytest.mark.parametrize("help_flag", ["-h", "--help"])
def test_command_can_forward_help(standalone, help_flag):
    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "tool",
            "plugin": {"help": "Plugin commands", "add_help": False},
        },
    })
    resolved = CliDefResolver().resolve(cli_def)
    builder = ArgparseBuilder()
    parser = (
        builder.build_single_command(resolved.commands[0])
        if standalone else builder.build(resolved)
    )
    remaining_args = ["child", "input.arxml", help_flag]
    argv = remaining_args if standalone else ["plugin", *remaining_args]

    parsed, remaining = parser.parse_known_args(argv)

    assert parsed._command.key == "plugin"
    assert remaining == remaining_args


@pytest.mark.parametrize("standalone", [False, True])
@pytest.mark.parametrize("add_help", [None, True])
def test_command_keeps_automatic_help(standalone, add_help, capsys):
    command = {"help": "Plugin commands"}
    if add_help is not None:
        command["add_help"] = add_help
    cli_def = CliDefParser().parse_from_mapping({
        "cli": {"key": "tool", "plugin": command},
    })
    resolved = CliDefResolver().resolve(cli_def)
    builder = ArgparseBuilder()
    parser = (
        builder.build_single_command(resolved.commands[0])
        if standalone else builder.build(resolved)
    )
    argv = ["--help"] if standalone else ["plugin", "--help"]

    with pytest.raises(SystemExit) as exc_info:
        parser.parse_known_args(argv)

    assert exc_info.value.code == 0
    assert "-h, --help" in capsys.readouterr().out


def test_argparse_hidden_command_is_executable_but_not_listed(capsys):
    cli_def = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "tool",
            "public": {"help": "Public command"},
            "plumbing": {
                "help": "Plumbing command",
                "visibility": "hidden",
            },
        },
    })
    resolved = CliDefResolver().resolve(cli_def)
    parser = ArgparseBuilder().build(resolved)

    parsed = parser.parse_args(["plumbing"])
    parser.print_help()
    help_output = capsys.readouterr().out

    assert parsed._command.key == "plumbing"
    assert "Public command" in help_output
    assert "Plumbing command" not in help_output
    assert "plumbing" not in help_output


def test_argparse_builder_minimum(minimum_cli_def_path):
    cliDef = prepare_cli_def(minimum_cli_def_path)
    assert cliDef is not None
    builder = ArgparseBuilder()
    arg_parser = builder.build(cliDef)
    assert arg_parser is not None

    for node in cliDef.iter_all_nodes():
        assert node.defpath in builder.defpath_mapping

    parsed, remain = arg_parser.parse_known_args(["unexpected_param"])
    assert not hasattr(parsed, "unexpected_param")
    assert len(remain) == 1


def test_cli_def_parser_simple(simple_cli_def_path):
    cliDef = prepare_cli_def(simple_cli_def_path)
    assert cliDef is not None
    builder = ArgparseBuilder()
    arg_parser = builder.build(cliDef)
    assert arg_parser is not None

    for node in cliDef.iter_all_nodes():
        assert node.defpath in builder.defpath_mapping

    input1 = ["param1", "unexpected_param"]
    parsed, remain = arg_parser.parse_known_args(input1)
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option is None
    assert parsed.flag_option == False
    assert parsed.choice_option == "a"
    assert len(remain) == 1
    assert remain == ["unexpected_param"]

    input2 = ["param1", "unexpected_param", "--option", "value_for_option"]
    parsed, remain = arg_parser.parse_known_args(input2)
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option == "value_for_option"
    assert parsed.flag_option == False
    assert parsed.choice_option == "a"
    assert len(remain) == 1
    assert remain == ["unexpected_param"]

    input3 = ["param1", "unexpected_param", "--option", "value_for_option", "--flag"]
    parsed, remain = arg_parser.parse_known_args(input3)
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option == "value_for_option"
    assert parsed.flag_option == True
    assert parsed.choice_option == "a"
    assert len(remain) == 1
    assert remain == ["unexpected_param"]

    input4 = ["param1", "unexpected_param", "--option", "value_for_option", "--flag", "--choice", "b"]
    parsed, remain = arg_parser.parse_known_args(input4)
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option == "value_for_option"
    assert parsed.flag_option == True
    assert parsed.choice_option == "b"
    assert len(remain) == 1
    assert remain == ["unexpected_param"]

    
def test_argparse_builder_command(command_cli_def_path):
    cliDef = prepare_cli_def(command_cli_def_path)
    assert cliDef is not None
    builder = ArgparseBuilder()
    arg_parser = builder.build(cliDef)
    assert arg_parser is not None

    for node in cliDef.iter_all_nodes():
        if isinstance(node, ResolvedArgumentDef) and node.has_bound_value:
            continue
        assert node.defpath in builder.defpath_mapping

    input1 = ["command1", "param1"]
    parsed, remain = arg_parser.parse_known_args(input1)
    assert parsed.command == "command1", parsed
    assert len(remain) == 1
    assert "param1" in remain

    input2 = ["command2", "param1", "--option", "value_of_option", "--flag"]
    parsed, remain = arg_parser.parse_known_args(input2)
    assert parsed.command == "command2", parsed
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option == "value_of_option"
    assert parsed.flag_option == True
    assert len(remain) == 0

    input3 = ["command3", "param1", "--option", "value_of_option", "--flag"]
    parsed, remain = arg_parser.parse_known_args(input3)
    assert parsed.command == "command3", parsed
    assert len(remain) == 4
    assert remain == ["param1", "--option", "value_of_option", "--flag"]

    input4 = ["command4", "param1", "--option", "value_of_option", "--flag"]
    parsed, remain = arg_parser.parse_known_args(input4)
    assert parsed.command == "command4", parsed
    #assert "param1" in parsed.positional_param1
    assert parsed.optional_option == "value_of_option"
    assert parsed.flag_option == True
    assert remain == ["param1"] # fixed


def test_argparse_builder_command_w_template(command_w_template_cli_def_path):
    cliDef = prepare_cli_def(command_w_template_cli_def_path)
    assert cliDef is not None
    builder = ArgparseBuilder()
    arg_parser = builder.build(cliDef)
    assert arg_parser is not None

    for node in cliDef.iter_all_nodes():
        assert node.defpath in builder.defpath_mapping

    input1 = ["command1", "param1"]
    parsed, remain = arg_parser.parse_known_args(input1)
    assert parsed.command == "command1", parsed
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option is None
    assert parsed.flag_option == False
    assert parsed.choice_option == "a"
    assert len(remain) == 0

    input2 = ["command2", "param1", "--option", "value_of_option", "--flag", "--choice", "b"]
    parsed, remain = arg_parser.parse_known_args(input2)
    assert parsed.command == "command2", parsed
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option == "value_of_option"
    assert parsed.flag_option == True
    assert parsed.choice_option == "b"
    assert len(remain) == 0

    input3 = ["command3", "param1", "--option", "value_of_option", "--flag", "--choice", "c"]
    parsed, remain = arg_parser.parse_known_args(input3)
    assert parsed.command == "command3", parsed
    assert parsed.flag_option == True
    assert parsed.choice_option == "c"
    assert len(remain) == 3
    assert remain == ["param1", "--option", "value_of_option"]

    input4 = ["command4", "param1", "--option", "value_of_option", "--flag", "--choice", "c"]
    parsed, remain = arg_parser.parse_known_args(input4)
    assert parsed.command == "command4", parsed
    assert len(remain) == 6
    assert remain == input4[1:]


def test_argparse_builder_subcommand(subcommand_cli_def_path):
    cliDef = prepare_cli_def(subcommand_cli_def_path)
    assert cliDef is not None
    builder = ArgparseBuilder()
    arg_parser = builder.build(cliDef)
    assert arg_parser is not None

    for node in cliDef.iter_all_nodes():
        if isinstance(node, ResolvedArgumentDef) and node.has_bound_value:
            continue
        assert node.defpath in builder.defpath_mapping

    input1 = ["command1", "subcommand1_1"]
    parsed, remain = arg_parser.parse_known_args(input1)
    assert parsed.command == "command1", parsed
    assert parsed.subcommand == "subcommand1_1", parsed
    assert len(remain) == 0

    input1 = ["command1", "subcommand1_2", "param1"]
    parsed, remain = arg_parser.parse_known_args(input1)
    assert parsed.command == "command1", parsed
    assert parsed.subcommand == "subcommand1_2", parsed
    assert "param1" in parsed.positional_param1
    assert parsed.optional_option is None
    assert parsed.flag_option == False
    assert len(remain) == 0


def test_argparse_builder_subcommand_w_template(subcommand_w_template_cli_def_path):
    cliDef = prepare_cli_def(subcommand_w_template_cli_def_path)
    assert cliDef is not None
    builder = ArgparseBuilder()
    arg_parser = builder.build(cliDef)
    assert arg_parser is not None

    for node in cliDef.iter_all_nodes():
        if isinstance(node, ResolvedArgumentDef) and node.has_bound_value:
            continue
        assert node.defpath in builder.defpath_mapping

    input1 = ["command1", "subcommand1_1", "param1"]
    parsed, remain = arg_parser.parse_known_args(input1)
    assert parsed.command == "command1", parsed
    assert parsed.subcommand == "subcommand1_1", parsed
    assert "param1" in parsed.positional_param1, parsed
    assert parsed.optional_option is None
    assert parsed.flag_option == False
    assert parsed.choice_option == "a"
    assert len(remain) == 0

    input2 = ["command1", "subcommand1_2", "param1", "--option", "myoption", "--flag", "--choice", "b"]
    parsed, remain = arg_parser.parse_known_args(input2)
    assert parsed.command == "command1", parsed
    assert parsed.subcommand == "subcommand1_2", parsed
    assert "param1" in parsed.positional_param1, parsed
    assert parsed.optional_option == "myoption"
    assert parsed.flag_option == True
    assert parsed.choice_option == "b"
    assert len(remain) == 0

    input3 = ["command1", "subcommand1_3", "param1", "--option", "myoption", "--flag", "--choice", "b"]
    parsed, remain = arg_parser.parse_known_args(input3)
    assert parsed.command == "command1", parsed
    assert parsed.subcommand == "subcommand1_3", parsed
    assert parsed.flag_option == True
    assert parsed.choice_option == "b"
    assert remain == ["param1", "--option", "myoption"]

    input4 = ["command1", "subcommand1_4", "param1", "--option", "myoption", "--flag", "--choice", "b"]
    parsed, remain = arg_parser.parse_known_args(input4)
    assert parsed.command == "command1", parsed
    assert parsed.subcommand == "subcommand1_4", parsed
    assert remain == input4[2:]


    input5 = ["command2", "subcommand2_1", "param1"]
    parsed, remain = arg_parser.parse_known_args(input5)
    assert parsed.command == "command2", parsed
    assert parsed.subcommand == "subcommand2_1", parsed
    #assert "param1" in parsed.positional_param2, parsed
    assert parsed.optional_option2 is None
    assert parsed.flag_option2 == False
    assert parsed.choice_option2 == "a"
    assert remain == ["param1"]

    input2 = ["command2", "subcommand2_2", "param1", "--option", "myoption", "--flag", "--choice", "b"]
    parsed, remain = arg_parser.parse_known_args(input2)
    assert parsed.command == "command2", parsed
    assert parsed.subcommand == "subcommand2_2", parsed
    #assert "param1" in parsed.positional_param2, parsed
    assert parsed.optional_option2 == "myoption"
    assert parsed.flag_option2 == True
    assert parsed.choice_option2 == "b"
    assert remain == ["param1"]
