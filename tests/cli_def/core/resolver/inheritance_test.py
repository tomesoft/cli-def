from pathlib import Path
import logging

from cli_def.core.parser import CliDefParser
from cli_def.core.resolver import CliDefResolver
from cli_def.core.models import ResolvedCliDef


def resolve_text(toml_text: str) -> ResolvedCliDef:
    cli_def = CliDefParser().parse_from_toml_text(toml_text)
    assert cli_def is not None
    result = CliDefResolver().resolve(cli_def)
    assert isinstance(result, ResolvedCliDef)
    return result


def test_child_argument_overrides_inherited_argument():
    result = resolve_text("""
[cli]
key = "Override"

[cli._base]
help = "base"
entrypoint = "base:run"
args = [
  {key = "shared", option = "--shared", type = "str", default = "base", choices = ["base", "common"]},
]

[cli.child]
inherit_from = ["_base"]
help = "child"
args = [
  {key = "shared", option = "--value", type = "str", default = "child", choices = ["child", "common"]},
]
""")

    child = result.find_by_defpath("/Override/child")
    assert child is not None
    assert child.help == "child"
    assert child.entrypoint == "base:run"
    assert len(child.arguments) == 1

    shared = child.arguments[0]
    assert shared.key == "shared"
    assert shared.option == "--value"
    assert shared.default == "child"
    assert shared.choices == ["child", "common"]
    assert shared.defpath == "/Override/child/shared"


def test_multiple_inheritance_uses_later_template_for_duplicate_arguments():
    result = resolve_text("""
[cli]
key = "Precedence"

[cli._first]
args = [
  {key = "shared", option = "--first", default = "first"},
  {key = "first_only", type = "int"},
]

[cli._second]
args = [
  {key = "shared", option = "--second", default = "second"},
  {key = "second_only", type = "bool"},
]

[cli.child]
inherit_from = ["_first", "_second"]
""")

    child = result.find_by_defpath("/Precedence/child")
    assert child is not None
    assert [arg.key for arg in child.arguments] == [
        "shared",
        "first_only",
        "second_only",
    ]

    shared = child.arguments[0]
    assert shared.option == "--second"
    assert shared.default == "second"


def test_wildcard_inheritance_and_empty_inheritance():
    result = resolve_text("""
[cli]
key = "Wildcards"

[cli._early]
args = [{key = "early", type = "str"}]

[cli._template]
args = [
  {key = "common", type = "str"},
  {key = "template_only", type = "bool"},
]

[cli.inherits]
inherit_from = ["*"]

[cli.defies]
inherit_from = []
""")

    inherits = result.find_by_defpath("/Wildcards/inherits")
    defies = result.find_by_defpath("/Wildcards/defies")
    assert inherits is not None
    assert defies is not None

    assert {arg.key for arg in inherits.arguments} == {"common", "template_only"}
    assert defies.arguments == []


def test_inherited_bind_values_win_only_when_valid():
    result = resolve_text("""
[cli]
key = "Bindings"

[cli._base]
args = [
  {key = "target", type = "str"},
  {key = "unused", type = "str"},
]
bind = {target = "base", unused = "base-unused"}

[cli.child]
inherit_from = ["_base"]
bind = {target = "child", missing = "warning"}
""")

    child = result.find_by_defpath("/Bindings/child")
    assert child is not None
    assert child.bound_params == {
        "target": "child",
        "unused": "base-unused",
        "missing": "warning",
    }

    target = next(arg for arg in child.arguments if arg.key == "target")
    unused = next(arg for arg in child.arguments if arg.key == "unused")
    assert target.has_bound_value
    assert target.bound_value == "child"
    assert unused.bound_value == "base-unused"


def test_subcommand_full_path_inheritance_and_missing_predecessor():
    result = resolve_text("""
[cli]
key = "Subcommands"

[cli.parent]

[cli.parent._template]
args = [{key = "templated", type = "str"}]

[cli.parent.child]
inherit_from = ["/Subcommands/parent/_template"]

[cli.parent.missing]
inherit_from = ["/Missing/template"]
""")

    child = result.find_by_defpath("/Subcommands/parent/child")
    missing = result.find_by_defpath("/Subcommands/parent/missing")
    assert child is not None
    assert missing is not None
    assert [arg.key for arg in child.arguments] == ["templated"]
    assert missing.arguments == []


def test_included_concrete_command_template_is_inherited_by_local_child(tmp_path):
    included = tmp_path / "included.toml"
    included.write_text("""
[cli]
key = "Included"

[cli._base]
args = [
  {key = "from_template", option = "--from-template", type = "str", default = "template"},
]

[cli.A]
inherit_from = ["_base"]
""")

    source = tmp_path / "source.toml"
    source.write_text("""
[cli]
key = "Combined"
include = ["included.toml"]

[cli.B]
inherit_from = ["A"]
""")

    cli_def = CliDefParser().parse_from_toml(source)
    assert cli_def is not None
    result = CliDefResolver().resolve(cli_def)

    command_a = result.find_by_defpath("/Combined/A")
    command_b = result.find_by_defpath("/Combined/B")
    assert command_a is not None
    assert command_b is not None

    assert [arg.key for arg in command_a.arguments] == ["from_template"]
    assert [arg.key for arg in command_b.arguments] == ["from_template"]
    assert command_b.arguments[0].option == "--from-template"
    assert command_b.arguments[0].default == "template"


def test_cyclic_inheritance_warns_and_does_not_break_later_resolves(caplog):
    parser = CliDefParser()
    cyclic = parser.parse_from_toml_text("""
[cli]
key = "Cycle"

[cli.A]
inherit_from = ["B"]

[cli.B]
inherit_from = ["A"]
""")
    valid = parser.parse_from_toml_text("""
[cli]
key = "Valid"

[cli._base]
args = [{key = "value", type = "str"}]

[cli.A]
inherit_from = ["_base"]

[cli.B]
inherit_from = ["A"]
""")
    assert cyclic is not None
    assert valid is not None
    resolver = CliDefResolver()

    with caplog.at_level(logging.WARNING):
        resolver.resolve(cyclic)
    assert "Cyclic inheritance detected" in caplog.text

    resolved = resolver.resolve(valid)
    command = resolved.find_by_defpath("/Valid/B")
    assert command is not None
    assert [arg.key for arg in command.arguments] == ["value"]


def test_include_template_inheritance_and_missing_include(tmp_path):
    included = tmp_path / "included.toml"
    included.write_text("""
[cli]
key = "Included"

[cli._base]
args = [
  {key = "included_arg", option = "--included", type = "str", default = "from_include"},
]
""")

    source = tmp_path / "source.toml"
    source.write_text("""
[cli]
key = "Combined"
include = ["included.toml", "missing.toml"]

[cli.child]
inherit_from = ["_base"]
args = [
  {key = "local_arg", type = "int"},
]
""")

    cli_def = CliDefParser().parse_from_toml(source)
    assert cli_def is not None
    result = CliDefResolver().resolve(cli_def)

    child = result.find_by_defpath("/Combined/child")
    assert child is not None
    assert [arg.key for arg in child.arguments] == [
        "included_arg",
        "local_arg",
    ]
    assert child.arguments[0].option == "--included"
    assert child.arguments[0].default == "from_include"
