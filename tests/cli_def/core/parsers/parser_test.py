import pytest
from pytest import fixture
from pathlib import Path

from cli_def.core.parser import (
    CliDefParser,
)
from cli_def.core.resolver import CliDefResolver
from cli_def.core.models import (
    ArgumentDef,
    CliDef,
    MultDef,
    SpecTypeDef,
)
from cli_def.core.models.common.spec_type_def import SpecTypeDef as CommonSpecTypeDef
from cli_def.core.models.spec_type import SpecTypeDef as SpecTypeDefCompat


def test_spec_type_def_imports_refer_to_common_model():
    assert SpecTypeDef is CommonSpecTypeDef is SpecTypeDefCompat


@pytest.mark.parametrize("reference", [
    "identifier",
    SpecTypeDef("identifier"),
    SpecTypeDef("identifier", base_type="any"),
    SpecTypeDef("identifier", base_type=None),
])
def test_argument_normalizes_spec_type_reference(reference):
    arg = ArgumentDef("name", spec_type=reference)
    assert arg.spec_type is not None
    assert arg.spec_type.key == "identifier"
    assert ArgumentDef("other").spec_type is None


def test_default_base_type_is_any_in_raw_and_resolved_definitions():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.identifier]
regex_pattern = '[a-z]+'
[cli]
key = "Demo"
args = [{key = "known", spec_type = "identifier"}, {key = "unknown", spec_type = "custom"}]
""")
    assert raw is not None
    raw_spec = raw.arguments[0].spec_type
    assert raw_spec is not None and raw_spec.base_type == "any"
    assert raw.spec_types["identifier"].base_type == "any"
    resolved = CliDefResolver().resolve(raw)
    known_spec = resolved.arguments[0].spec_type
    unknown_spec = resolved.arguments[1].spec_type
    assert known_spec is not None and known_spec.base_type == "any"
    assert unknown_spec is not None and unknown_spec.base_type == "any"


@pytest.mark.parametrize("reference", [
    SpecTypeDef("identifier", "[a-z]+"),
    SpecTypeDef("identifier", base_type="str"),
    SpecTypeDef("identifier", base_type="num"),
    SpecTypeDef("identifier", choices=["one"]),
    SpecTypeDef("identifier", min=1),
    SpecTypeDef("identifier", exists=True),
    SpecTypeDef("identifier", kind="file"),
    SpecTypeDef("identifier", suffixes=[".txt"]),
    SpecTypeDef("identifier", extends="other"),
    42,
])
def test_argument_rejects_non_reference_spec_type(reference):
    with pytest.raises(ValueError, match="spec_type"):
        ArgumentDef("name", spec_type=reference)


def data_path() -> Path:
    return Path(__file__).parent.parent.parent.parent / "data"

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

@fixture
def include_base_cli_def_path():
    return data_path() / "cli_def_include_base.toml"

@fixture
def include_base_cmd_cli_def_path():
    return data_path() / "cli_def_include_base_cmd.toml"

@pytest.mark.parametrize("definition, error", [
    ('regex_pattern = "["', "Invalid regex_pattern"),
    ("regex_pattern = 42", "must be a string"),
    ('regex_pattern = "[0-9]+"\nbase_type = "int"', "base_type.*must be 'num'"),
    ('regex_pattern = "[a-z]+"\nchoices = ["a"]', "must contain exactly one"),
    ("choices = []", "non-empty list of strings"),
    ('choices = ["a", 1]', "non-empty list of strings"),
    ('choices = "a"', "must be a list"),
    ("unknown = true", "must contain exactly one"),
    ('base_type = "num"\nchoices = []', "non-empty list of integers"),
    ('base_type = "num"\nchoices = [1, 2.5]', "non-empty list of integers"),
    ('base_type = "num"\nchoices = [1, true]', "non-empty list of integers"),
    ('base_type = "num"\nchoices = ["1"]', "non-empty list of integers"),
    ('base_type = "num"\nmin = 3\nmax = 2', "min must not exceed max"),
    ('base_type = "num"\nmin = 1.5', "min/max.*must be integers"),
    ('base_type = "num"\nmax = true', "min/max.*must be integers"),
    ('min = 1', "min/max.*require base_type"),
    ('base_type = "num"\nchoices = [1]\nmin = 1', "must contain exactly one"),
    ('base_type = "num"\nregex_pattern = "[0-9]+"\nmax = 5', "must contain exactly one"),
    ('exists = true', "requires base_type 'posix_path'"),
    ('base_type = "num"\nexists = true', "requires base_type 'posix_path'"),
    ('base_type = "posix_path"\nexists = false', "exists.*must be true"),
    ('base_type = "posix_path"\nexists = 1', "exists.*must be true"),
    ('base_type = "posix_path"\nexists = true\nkind = "device"', "kind.*must be"),
    ('base_type = "posix_path"\nkind = "file"', "must contain exactly one"),
    ('base_type = "posix_path"\nexists = true\nregex_pattern = ".+"', "must contain exactly one"),
    ('extends = ""', "extends.*non-empty string"),
    ('extends = 42', "extends.*non-empty string"),
    ('extends = "word"\nbase_type = "num"', "extends.*cannot be combined"),
    ('extends = "word"\nregex_pattern = ".+"', "must contain exactly one"),
])
def test_invalid_spec_type_definition_is_rejected(definition, error):
    source = f'[cli]\nkey = "Demo"\n[spec_types.identifier]\n{definition}\n'
    with pytest.raises(ValueError, match=error):
        CliDefParser().parse_from_toml_text(source)


def test_spec_types_are_merged_across_includes_and_resolved(tmp_path):
    (tmp_path / "types.toml").write_text(
        "[spec_types.identifier]\nregex_pattern = '[a-z]+'\n", encoding="utf-8"
    )
    source = tmp_path / "cli.toml"
    source.write_text("""
[cli]
key = "Demo"
include = ["types.toml"]
args = [{key = "name", spec_type = "identifier"}]
[cli._template]
args = [{key = "code", spec_type = "number"}]
[cli.run]
inherit_from = ["_template"]
[spec_types.number]
regex_pattern = '[0-9]+'
""", encoding="utf-8")
    raw = CliDefParser().parse_from_toml(source)
    assert raw is not None
    assert raw.spec_types["number"] == SpecTypeDef("number", "[0-9]+")
    assert raw.arguments[0].spec_type == SpecTypeDef("identifier")
    resolved = CliDefResolver().resolve(raw)
    assert set(resolved.spec_types) == {"identifier", "number"}
    assert resolved.spec_types["identifier"] == SpecTypeDef("identifier", "[a-z]+")
    assert resolved.arguments[0].spec_type is resolved.spec_types["identifier"]
    assert resolved.commands[0].arguments[0].spec_type is resolved.spec_types["number"]
    assert resolved.spec_type_validators["identifier"].validate("abc") == "abc"


def test_alias_resolves_across_includes_and_preserves_its_name(tmp_path):
    (tmp_path / "types.toml").write_text(
        "[spec_types.word]\nregex_pattern = '[a-z]+'\n", encoding="utf-8"
    )
    source = tmp_path / "cli.toml"
    source.write_text("""
[spec_types.first]
extends = "word"
[spec_types.second]
extends = "first"
[cli]
key = "Demo"
include = ["types.toml"]
args = [{key = "name", spec_type = "second"}]
""", encoding="utf-8")
    raw = CliDefParser().parse_from_toml(source)
    assert raw is not None
    assert raw.spec_types["second"].extends == "first"
    resolved = CliDefResolver().resolve(raw)
    assert resolved.arguments[0].spec_type is resolved.spec_types["second"]
    assert resolved.arguments[0].spec_type.key == "second"
    assert resolved.spec_types["second"].regex_pattern == "[a-z]+"
    assert list(resolved.spec_types) == ["word"] + list(raw.spec_types)
    assert resolved.spec_type_validators["second"].validate("abc") == "abc"
    with pytest.raises(ValueError):
        resolved.spec_type_validators["second"].validate("ABC")


@pytest.mark.parametrize("definitions, error", [
    ({"alias": SpecTypeDef("alias", extends="missing")}, "Unknown spec type alias target"),
    ({"alias": SpecTypeDef("alias", extends="alias")}, "Cyclic spec type alias"),
    ({"a": SpecTypeDef("a", extends="b"), "b": SpecTypeDef("b", extends="a")},
     "Cyclic spec type alias"),
    ({"alias": SpecTypeDef("alias", "[a-z]+", extends="word")}, "cannot be combined"),
])
def test_invalid_aliases_fail_on_resolution(definitions, error):
    with pytest.raises(ValueError, match=error):
        CliDefResolver().resolve(CliDef("Demo", spec_types=definitions))


def test_alias_inherits_choice_and_flag_constraints():
    definitions = {
        "alias": SpecTypeDef("alias", extends="number"),
        "number": SpecTypeDef("number", base_type="num", choices=[1, 2]),
    }
    resolved = CliDefResolver().resolve(CliDef(
        "Demo", spec_types=definitions, arguments=[ArgumentDef("value", spec_type="alias")]
    ))
    assert resolved.arguments[0].choices == [1, 2]
    assert list(resolved.spec_types) == list(definitions)
    assert resolved.arguments[0].spec_type.base_type == "num"
    with pytest.raises(ValueError, match="subset"):
        CliDefResolver().resolve(CliDef(
            "Demo", spec_types=definitions,
            arguments=[ArgumentDef("value", spec_type="alias", choices=[3])],
        ))
    with pytest.raises(ValueError, match="flag"):
        CliDefResolver().resolve(CliDef(
            "Demo", spec_types=definitions,
            arguments=[ArgumentDef("value", option="--value", is_flag=True, spec_type="alias")],
        ))


def test_alias_can_reference_builtin_type():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.name]
extends = "ascii_identifier"
[cli]
key = "Demo"
include = ["builtin:spec_types.toml"]
args = [{key = "name", spec_type = "name"}]
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    assert resolved.spec_type_validators["name"].validate("abc123") == "abc123"
    with pytest.raises(ValueError):
        resolved.spec_type_validators["name"].validate("123")


@pytest.mark.parametrize("target", [
    SpecTypeDef("target", base_type="num", min=1),
    SpecTypeDef("target", base_type="posix_path", exists=True),
])
def test_alias_inherits_range_and_path_flag_restrictions(target):
    with pytest.raises(ValueError, match="flag"):
        CliDefResolver().resolve(CliDef(
            "Demo", spec_types={"target": target, "alias": SpecTypeDef("alias", extends="target")},
            arguments=[ArgumentDef("value", option="--value", is_flag=True, spec_type="alias")],
        ))


def test_programmatic_spec_type_keeps_reserved_base_type_without_conversion():
    definition = SpecTypeDef("number", "[0-9]+", base_type="int")
    raw = CliDef("Demo", spec_types={"number": definition})
    resolved = CliDefResolver().resolve(raw)
    assert resolved.spec_types["number"] == definition
    assert resolved.spec_type_validators["number"].validate("123") == "123"


def test_programmatic_spec_type_rejects_mismatched_mapping_key():
    raw = CliDef("Demo", spec_types={"number": SpecTypeDef("other", "[0-9]+")})
    with pytest.raises(ValueError, match="does not match mapping key"):
        CliDefResolver().resolve(raw)


def test_programmatic_spec_type_rejects_invalid_regex_on_resolution():
    raw = CliDef("Demo", spec_types={"number": SpecTypeDef("number", "[")})
    with pytest.raises(ValueError, match="Invalid regex_pattern"):
        CliDefResolver().resolve(raw)


def test_programmatic_spec_type_rejects_reference_as_definition():
    raw = CliDef("Demo", spec_types={"number": SpecTypeDef("number")})
    with pytest.raises(ValueError, match="must contain exactly one"):
        CliDefResolver().resolve(raw)


@pytest.mark.parametrize("spec", [
    SpecTypeDef("word", choices=[]),
    SpecTypeDef("word", regex_pattern="[a-z]+", choices=["a"]),
])
def test_programmatic_invalid_choice_definition_is_rejected(spec):
    with pytest.raises(ValueError):
        CliDefResolver().resolve(CliDef("Demo", spec_types={"word": spec}))


def test_choice_definitions_are_immutable_and_references_resolve():
    choices = ["one", "two"]
    definition = SpecTypeDef("word", choices=choices)
    choices.append("three")
    raw = CliDef("Demo", arguments=[ArgumentDef("name", spec_type="word")],
                 spec_types={"word": definition})
    resolved = CliDefResolver().resolve(raw)
    assert definition.choices == ("one", "two")
    assert resolved.arguments[0].spec_type is definition
    inherited_choices = resolved.arguments[0].choices
    assert inherited_choices is not None
    assert list(inherited_choices) == ["one", "two"]


def test_argument_choices_must_narrow_spec_type_choices():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.color]
choices = ["red", "green", "blue"]
[cli]
key = "Demo"
args = [{key = "color", spec_type = "color", choices = ["red", "yellow"]}]
""")
    assert raw is not None
    with pytest.raises(ValueError, match="subset of spec type"):
        CliDefResolver().resolve(raw)


def test_choice_spec_cannot_be_used_for_a_flag():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.color]
choices = ["red", "green"]
[cli]
key = "Demo"
args = [{key = "color", option = "--color", is_flag = true, spec_type = "color"}]
""")
    assert raw is not None
    with pytest.raises(ValueError, match="cannot use spec type choices with a flag"):
        CliDefResolver().resolve(raw)


def test_integer_range_cannot_be_used_for_a_flag():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.range]
base_type = "num"
min = 1
[cli]
key = "Demo"
args = [{key = "value", option = "--value", is_flag = true, spec_type = "range"}]
""")
    assert raw is not None
    with pytest.raises(ValueError, match="cannot use numeric range with a flag"):
        CliDefResolver().resolve(raw)


def test_existing_path_cannot_be_used_for_a_flag():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.path]
base_type = "posix_path"
exists = true
[cli]
key = "Demo"
args = [{key = "value", option = "--value", is_flag = true, spec_type = "path"}]
""")
    assert raw is not None
    with pytest.raises(ValueError, match="cannot use path existence with a flag"):
        CliDefResolver().resolve(raw)


@pytest.mark.parametrize(("specification", "message"), [
    (
        'base_type = "posix_path"\nexists = true\nsuffixes = [".toml"]',
        "exactly one",
    ),
    (
        'base_type = "posix_path"\nexists = true\nkind = "directory"\n'
        'suffixes = [".toml"]',
        "require kind 'file'",
    ),
    (
        'base_type = "posix_path"\nexists = true\nkind = "file"\nsuffixes = []',
        "must be non-empty",
    ),
    (
        'base_type = "posix_path"\nexists = true\nkind = "file"\nsuffixes = ["toml"]',
        "starting with '.'",
    ),
])
def test_existing_path_suffixes_are_validated(specification, message):
    with pytest.raises(ValueError, match=message):
        CliDefParser().parse_from_toml_text(f"""
[spec_types.path]
{specification}
[cli]
key = "Demo"
""")


def test_programmatic_path_suffixes_require_a_file_path_definition():
    for spec in (
        SpecTypeDef("path", suffixes=[".toml"]),
        SpecTypeDef("path", regex_pattern=".+", suffixes=[".toml"]),
    ):
        with pytest.raises(ValueError):
            CliDefResolver().resolve(CliDef("Demo", spec_types={"path": spec}))


def test_existing_path_suffixes_are_preserved_through_aliases():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.toml_file]
base_type = "posix_path"
exists = true
kind = "file"
suffixes = [".toml"]
[spec_types.config_file]
extends = "toml_file"
[cli]
key = "Demo"
args = [{key = "path", spec_type = "config_file"}]
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    spec = resolved.arguments[0].spec_type
    assert spec is not None
    assert spec.suffixes == (".toml",)


def test_numeric_choice_spec_resolves_and_restricts_argument_choices():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.one_to_three]
base_type = "num"
choices = [1, 2, 3]
[cli]
key = "Demo"
args = [{key = "number", spec_type = "one_to_three", choices = [1, 2]}]
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    spec = resolved.arguments[0].spec_type
    assert spec is not None
    assert spec is resolved.spec_types["one_to_three"]
    assert spec.base_type == "num"
    assert spec.choices == (1, 2, 3)
    assert resolved.arguments[0].choices == [1, 2]


def test_programmatic_integer_range_rejects_invalid_bounds():
    for spec in (
        SpecTypeDef("range", base_type="num", min=2, max=1),
        SpecTypeDef("range", base_type="num", min=1, choices=[1]),
        SpecTypeDef("range", base_type="str", min=1),
    ):
        with pytest.raises(ValueError):
            CliDefResolver().resolve(CliDef("Demo", spec_types={"range": spec}))


def test_numeric_base_type_with_regex_is_metadata_only():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.word]
base_type = "num"
regex_pattern = '[a-z]+'
[cli]
key = "Demo"
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    assert resolved.spec_types["word"].base_type == "num"
    assert resolved.spec_type_validators["word"].validate("abc") == "abc"


@pytest.mark.parametrize("choices", ["[3]", "[true]", '["1"]', "[1.0]"])
def test_numeric_argument_choices_must_be_integer_subset(choices):
    raw = CliDefParser().parse_from_toml_text(f"""
[spec_types.digits]
base_type = "num"
choices = [1, 2]
[cli]
key = "Demo"
args = [{{key = "number", spec_type = "digits", choices = {choices}}}]
""")
    assert raw is not None
    with pytest.raises(ValueError, match="subset of spec type"):
        CliDefResolver().resolve(raw)


def test_resolver_does_not_reuse_definitions_from_previous_cli():
    resolver = CliDefResolver()
    declared = CliDefParser().parse_from_toml_text("""
[spec_types.word]
regex_pattern = '[a-z]+'
[cli]
key = "One"
args = [{key = "value", spec_type = "word"}]
""")
    undeclared = CliDefParser().parse_from_toml_text("""
[cli]
key = "Two"
args = [{key = "value", spec_type = "word"}]
""")
    assert declared is not None and undeclared is not None
    assert resolver.resolve(declared).arguments[0].spec_type == SpecTypeDef("word", "[a-z]+")
    assert resolver.resolve(undeclared).arguments[0].spec_type == SpecTypeDef("word")


def test_duplicate_spec_types_in_includes_are_rejected(tmp_path):
    (tmp_path / "types.toml").write_text(
        "[spec_types.identifier]\nregex_pattern = '[a-z]+'\n", encoding="utf-8"
    )
    source = tmp_path / "cli.toml"
    source.write_text("""
[cli]
key = "Demo"
include = ["types.toml"]
[spec_types.identifier]
regex_pattern = '[A-Z]+'
""", encoding="utf-8")
    raw = CliDefParser().parse_from_toml(source)
    assert raw is not None
    with pytest.raises(ValueError, match="Duplicate spec type: 'identifier'"):
        CliDefResolver().resolve(raw)


@pytest.mark.parametrize(("name", "valid", "invalid"), [
    ("ascii_identifier", ["A", "Ab12"], ["", "_name", "é"]),
    ("slug", ["hello", "one-23"], ["-a", "a-", "a--b", "Hello"]),
    ("uuid", ["123e4567-e89b-12d3-a456-426614174000",
              "123E4567-E89B-12D3-A456-426614174000"],
     ["123e4567-e89b-12d3-a456-42661417400", "x23e4567-e89b-12d3-a456-426614174000"]),
    ("hex", ["0", "aB09"], ["", "0x12", "gh"]),
    ("posix_path", ["/", ".", "資料/名前", "spaces /line\nbreak", "a\\b"],
     ["", "a\x00b"]),
])
def test_builtin_spec_types_from_text(name, valid, invalid):
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"
include = ["builtin:spec_types.toml"]
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    spec = resolved.spec_type_validators[name]
    for value in valid:
        assert spec.validate(value) == value
    for value in invalid:
        with pytest.raises(ValueError):
            spec.validate(value)
    assert raw.spec_types == {}


def test_builtin_include_merges_with_local_include(tmp_path):
    (tmp_path / "custom.toml").write_text(
        "[spec_types.custom]\nregex_pattern = '[0-9]+'\n", encoding="utf-8"
    )
    source = tmp_path / "cli.toml"
    source.write_text("""
[cli]
key = "Demo"
include = ["builtin:spec_types.toml", "custom.toml"]
""", encoding="utf-8")
    raw = CliDefParser().parse_from_toml(source)
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    assert resolved.spec_type_validators["ascii_identifier"].validate("A1") == "A1"
    assert resolved.spec_type_validators["custom"].validate("12") == "12"


@pytest.mark.parametrize("includes", [
    '["builtin:spec_types.toml", "builtin:spec_types.toml"]',
    '["builtin:spec_types.toml", "custom.toml"]',
])
def test_builtin_include_rejects_duplicate_types(tmp_path, includes):
    (tmp_path / "custom.toml").write_text(
        "[spec_types.slug]\nregex_pattern = '[a-z]+'\n", encoding="utf-8"
    )
    source = tmp_path / "cli.toml"
    source.write_text(f'[cli]\nkey = "Demo"\ninclude = {includes}\n', encoding="utf-8")
    raw = CliDefParser().parse_from_toml(source)
    assert raw is not None
    with pytest.raises(ValueError, match="Duplicate spec type"):
        CliDefResolver().resolve(raw)


def test_unknown_builtin_include_fails():
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"
include = ["builtin:missing.toml"]
""")
    assert raw is not None
    with pytest.raises(ValueError, match="Unknown builtin include"):
        CliDefResolver().resolve(raw)


def test_cli_def_parser_minimum(minimum_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(minimum_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.key == "MinimumCLI"
    assert result.defpath == "/MinimumCLI"
    assert result.deflevel == 0
    assert result.help == "HELP", result
    assert len(result.arguments) == 0
    assert result.commands is not None
    assert len(result.commands) == 0
    assert result.source == minimum_cli_def_path

    nodes = list(result.iter_all_nodes())
    assert len(nodes) == 1


def test_cli_def_parser_command_visibility():
    result = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "show": {},
            "plumbing": {"visibility": "hidden"},
        },
    })

    assert result.commands[0].visibility == "public"
    assert result.commands[1].visibility == "hidden"

    with pytest.raises(ValueError, match="Invalid command visibility"):
        CliDefParser().parse_from_mapping({
            "cli": {
                "key": "Tool",
                "bad": {"visibility": "internal"},
            },
        })


def test_cli_def_parser_simple(simple_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(simple_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.key == "SimpleCLI"
    assert result.defpath == "/SimpleCLI"
    assert result.help == "HELP", result
    assert len(result.arguments) == 4
    argdef0 = result.arguments[0]
    assert argdef0.key == "positional_param1"
    assert argdef0.defpath == "/SimpleCLI/positional_param1"
    assert argdef0.deflevel == 1
    assert argdef0.option == None
    assert argdef0.mult == MultDef(1, 1)
    assert argdef0.type == "str"
    assert argdef0.spec_type == SpecTypeDef("path")
    assert len(argdef0.extra_defs) == 0
    argdef1 = result.arguments[1]
    assert argdef1.key == "optional_option"
    assert argdef1.defpath == "/SimpleCLI/optional_option"
    assert argdef1.option == "--option"
    assert argdef1.mult == MultDef(0, 1)
    assert argdef1.type == "str"
    assert len(argdef1.extra_defs) == 0
    argdef2 = result.arguments[2]
    assert argdef2.key == "flag_option"
    assert argdef2.defpath == "/SimpleCLI/flag_option"
    assert argdef2.option == "--flag"
    assert argdef2.mult == MultDef(0, 1)
    assert argdef2.type == "bool"
    assert argdef2.is_flag
    # assert len(argdef2.extra_defs) == 1
    # assert argdef2.extra_defs["action"] == "store_true"
    argdef3 = result.arguments[3]
    assert argdef3.key == "choice_option"
    assert argdef3.defpath == "/SimpleCLI/choice_option"
    assert argdef3.option == "--choice"
    assert argdef3.mult == MultDef(0, 1)
    assert argdef3.type == "str"
    assert argdef3.choices == ["a", "b", "c"]
    assert argdef3.default == "a"
    assert len(argdef3.extra_defs) == 0

    assert result.commands is not None
    assert len(result.commands) == 0

    nodes = list(result.iter_all_nodes())
    assert len(nodes) == 5


def test_cli_def_parser_command(command_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(command_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.key == "MyCLI"
    assert result.defpath == "/MyCLI"
    assert result.help == "HELP", result

    assert result.commands is not None
    assert len(result.commands) == 4
    cmd1, cmd2, cmd3, cmd4 = result.commands
    assert not cmd1.is_template
    assert cmd1.key == "command1"
    assert cmd1.defpath == "/MyCLI/command1"
    assert cmd1.deflevel == 1
    assert cmd1.help == "HELP of command1"
    assert not cmd2.is_template
    assert cmd2.key == "command2"
    assert cmd2.defpath == "/MyCLI/command2"
    assert cmd2.help == "HELP of command2"

    assert len(cmd1.arguments) == 0

    assert len(cmd2.arguments) == 4
    argdef0 = cmd2.arguments[0]
    assert argdef0.key == "positional_param1"
    assert argdef0.defpath == "/MyCLI/command2/positional_param1"
    assert argdef0.deflevel == 2
    assert argdef0.option == None
    assert argdef0.mult == MultDef(1, 1)
    assert argdef0.type == "str"
    assert argdef0.spec_type == SpecTypeDef("path")
    assert len(argdef0.extra_defs) == 0
    argdef1 = cmd2.arguments[1]
    assert argdef1.key == "optional_option"
    assert argdef1.defpath == "/MyCLI/command2/optional_option"
    assert argdef1.option == "--option"
    assert argdef1.mult == MultDef(0, 1)
    assert argdef1.type == "str"
    assert len(argdef1.extra_defs) == 0
    argdef2 = cmd2.arguments[2]
    assert argdef2.key == "flag_option"
    assert argdef2.defpath == "/MyCLI/command2/flag_option"
    assert argdef2.is_flag
    assert argdef2.option == "--flag"
    assert argdef2.default == False
    assert len(argdef2.extra_defs) == 0
    argdef3 = cmd2.arguments[3]
    assert argdef3.key == "choice_option"
    assert argdef3.defpath == "/MyCLI/command2/choice_option"
    assert argdef3.option == "--choice"
    assert argdef3.mult == MultDef(0, 1)
    assert argdef3.type == "str"
    assert argdef3.choices == ["a", "b", "c"]
    assert argdef3.default == "a"
    assert len(argdef3.extra_defs) == 0

    assert not cmd3.is_template
    assert cmd3.key == "command3"
    assert cmd3.defpath == "/MyCLI/command3"
    assert cmd3.help == "HELP of command3"
    assert len(cmd3.arguments) == 0

    assert not cmd4.is_template
    assert cmd4.key == "command4"
    assert cmd4.defpath == "/MyCLI/command4"
    assert cmd4.help == "HELP of command4"
    assert len(cmd4.arguments) == 0
    assert cmd4.inherit_from is not None
    assert len(cmd4.inherit_from) == 1
    assert cmd4.inherit_from[0] == "command2"
    assert cmd4.bind == {"positional_param1": "fixed"}

    nodes = list(result.iter_all_nodes())
    assert len(nodes) == 9


def test_cli_def_parser_command_w_template(command_w_template_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(command_w_template_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.key == "MyCLI"
    assert result.help == "HELP", result

    assert len(result.commands) == 6
    cmd_tmpl_1, cmd_tmpl_2, cmd1, cmd2, cmd3, cmd4 = result.commands

    assert cmd_tmpl_1.key == "_command_templ_1"
    assert cmd_tmpl_1.defpath == "/MyCLI/_command_templ_1"
    assert cmd_tmpl_1.is_template
    assert cmd_tmpl_1.help is None
    assert cmd_tmpl_2.key == "_command_templ_2"
    assert cmd_tmpl_2.defpath == "/MyCLI/_command_templ_2"
    assert cmd_tmpl_2.is_template
    assert cmd_tmpl_2.help is None

    assert cmd1.key == "command1"
    assert cmd1.defpath == "/MyCLI/command1"
    assert cmd1.help == "HELP of command1"
    assert not cmd1.is_template
    assert cmd1.inherit_from == ["*"]
    assert len(cmd1.arguments) == 0
    assert cmd2.key == "command2"
    assert cmd2.defpath == "/MyCLI/command2"
    assert cmd2.help == "HELP of command2"
    assert not cmd2.is_template
    assert cmd2.inherit_from == ["_command_templ_1", "_command_templ_2"]
    assert len(cmd2.arguments) == 0
    assert cmd3.key == "command3"
    assert cmd3.defpath == "/MyCLI/command3"
    assert cmd3.help == "HELP of command3"
    assert not cmd3.is_template
    assert cmd3.inherit_from == ["_command_templ_2"]
    assert len(cmd3.arguments) == 0
    assert cmd4.key == "command4"
    assert cmd4.defpath == "/MyCLI/command4"
    assert cmd4.help == "HELP of command4"
    assert not cmd4.is_template
    assert cmd4.inherit_from == []
    assert len(cmd4.arguments) == 0

    assert len(cmd_tmpl_1.arguments) == 2
    argdef0 = cmd_tmpl_1.arguments[0]
    assert argdef0.key == "positional_param1"
    assert argdef0.defpath == "/MyCLI/_command_templ_1/positional_param1"
    assert argdef0.option == None
    assert argdef0.mult == MultDef(1, 1)
    assert argdef0.type == "str"
    assert argdef0.spec_type == SpecTypeDef("path")
    assert len(argdef0.extra_defs) == 0
    argdef1 = cmd_tmpl_1.arguments[1]
    assert argdef1.key == "optional_option"
    assert argdef1.defpath == "/MyCLI/_command_templ_1/optional_option"
    assert argdef1.option == "--option"
    assert argdef1.mult == MultDef(0, 1)
    assert argdef1.type == "str"
    assert len(argdef1.extra_defs) == 0


    assert len(cmd_tmpl_2.arguments) == 2
    argdef2 = cmd_tmpl_2.arguments[0]
    assert argdef2.key == "flag_option"
    assert argdef2.defpath == "/MyCLI/_command_templ_2/flag_option"
    assert argdef2.option == "--flag"
    assert argdef2.is_flag
    assert argdef2.default == False
    argdef3 = cmd_tmpl_2.arguments[1]
    assert argdef3.key == "choice_option"
    assert argdef3.defpath == "/MyCLI/_command_templ_2/choice_option"
    assert argdef3.option == "--choice"
    assert argdef3.mult == MultDef(0, 1)
    assert argdef3.type == "str"
    assert argdef3.choices == ["a", "b", "c"]
    assert argdef3.default == "a"
    assert len(argdef3.extra_defs) == 0


    nodes = list(result.iter_all_nodes())
    assert len(nodes) == 11


def test_cli_def_parser_subcommand(subcommand_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(subcommand_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.help == "HELP", result

    assert len(result.commands) == 3
    cmd1, cmd2, cmd3 = result.commands
    assert not cmd1.is_template
    assert cmd1.key == "command1"
    assert cmd1.defpath == "/MyCLI/command1"
    assert cmd1.help == "HELP of command1"

    assert len(cmd1.subcommands) == 3
    subcmd1_1, subcmd1_2, subcmd1_3 = cmd1.subcommands

    assert subcmd1_1.key == "subcommand1_1"
    assert subcmd1_1.defpath == "/MyCLI/command1/subcommand1_1"
    assert subcmd1_1.deflevel == 2
    assert subcmd1_1.help == "HELP of subcommand1_1"
    assert len(subcmd1_1.arguments) == 0

    assert subcmd1_2.key == "subcommand1_2"
    assert subcmd1_2.defpath == "/MyCLI/command1/subcommand1_2"
    assert subcmd1_2.deflevel == 2
    assert subcmd1_2.help == "HELP of subcommand1_2"
    assert len(subcmd1_2.arguments) == 4
    argdef0 = subcmd1_2.arguments[0]
    assert argdef0.key == "positional_param1"
    assert argdef0.defpath == "/MyCLI/command1/subcommand1_2/positional_param1"
    assert argdef0.option == None
    assert argdef0.mult == MultDef(1, 1)
    assert argdef0.type == "str"
    assert argdef0.spec_type == SpecTypeDef("path")
    assert len(argdef0.extra_defs) == 0
    argdef1 = subcmd1_2.arguments[1]
    assert argdef1.key == "optional_option"
    assert argdef1.defpath == "/MyCLI/command1/subcommand1_2/optional_option"
    assert argdef1.option == "--option"
    assert argdef1.mult == MultDef(0, 1)
    assert argdef1.type == "str"
    assert len(argdef1.extra_defs) == 0
    argdef2 = subcmd1_2.arguments[2]
    assert argdef2.key == "flag_option"
    assert argdef2.defpath == "/MyCLI/command1/subcommand1_2/flag_option"
    assert argdef2.option == "--flag"
    assert argdef2.is_flag
    assert argdef2.default == False
    argdef3 = subcmd1_2.arguments[3]
    assert argdef3.key == "choice_option"
    assert argdef3.defpath == "/MyCLI/command1/subcommand1_2/choice_option"
    assert argdef3.option == "--choice"
    assert argdef3.mult == MultDef(0, 1)
    assert argdef3.type == "str"
    assert argdef3.choices == ["a", "b", "c"]
    assert argdef3.default == "a"
    assert len(argdef3.extra_defs) == 0

    assert subcmd1_3.key == "subcommand1_3"
    assert subcmd1_3.defpath == "/MyCLI/command1/subcommand1_3"
    assert subcmd1_3.deflevel == 2
    assert subcmd1_3.help == "HELP of subcommand1_3"
    assert len(subcmd1_3.arguments) == 0
    assert subcmd1_3.inherit_from == ["subcommand1_2"]
    assert subcmd1_3.bind == {"positional_param1": "fixed"}

    assert not cmd2.is_template
    assert cmd2.key == "command2"
    assert cmd2.defpath == "/MyCLI/command2"
    assert cmd2.help == "HELP of command2"
    assert len(cmd2.subcommands) == 2
    subcmd2_1, subcmd2_2 = cmd2.subcommands
    assert subcmd2_1.key == "subcommand2_1"
    assert subcmd2_1.defpath == "/MyCLI/command2/subcommand2_1"
    assert subcmd2_1.deflevel == 2
    assert subcmd2_1.help == "HELP of subcommand2_1"
    assert len(subcmd2_1.arguments) == 0
    assert subcmd2_2.key == "subcommand2_2"
    assert subcmd2_2.defpath == "/MyCLI/command2/subcommand2_2"
    assert subcmd2_2.deflevel == 2
    assert subcmd2_2.help == "HELP of subcommand2_2"
    assert len(subcmd2_2.arguments) == 0


    assert not cmd3.is_template
    assert cmd3.key == "command3"
    assert cmd3.defpath == "/MyCLI/command3"
    assert cmd3.help == "HELP of command3"
    assert cmd3.subcommands == []

    nodes = list(result.iter_all_nodes())
    assert len(nodes) == 13


def test_cli_def_parser_subcommand_w_template(subcommand_w_template_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(subcommand_w_template_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.help == "HELP", result

    assert len(result.commands) == 4
    cmd1, cmd2, cmd3, cmd4 = result.commands
    assert not cmd1.is_template
    assert cmd1.key == "command1"
    assert cmd1.defpath == "/MyCLI/command1"
    assert cmd1.help == "HELP of command1"
    assert len(cmd1.subcommands) == 6
    subcmd1_tmpl_1, subcmd1_tmpl_2, subcmd1_1, subcmd1_2, subcmd1_3, subcmd1_4 = cmd1.subcommands

    assert subcmd1_tmpl_1.key == "_subcommand_templ_1"
    assert subcmd1_tmpl_1.defpath == "/MyCLI/command1/_subcommand_templ_1"
    assert subcmd1_tmpl_1.is_template
    assert subcmd1_tmpl_1.deflevel == 2
    assert len(subcmd1_tmpl_1.arguments) == 2
    argdef0 = subcmd1_tmpl_1.arguments[0]
    assert argdef0.key == "positional_param1"
    assert argdef0.defpath == "/MyCLI/command1/_subcommand_templ_1/positional_param1"
    assert argdef0.option == None
    assert argdef0.mult == MultDef(1, 1)
    assert argdef0.type == "str"
    assert argdef0.spec_type == SpecTypeDef("path")
    assert len(argdef0.extra_defs) == 0
    argdef1 = subcmd1_tmpl_1.arguments[1]
    assert argdef1.key == "optional_option"
    assert argdef1.defpath == "/MyCLI/command1/_subcommand_templ_1/optional_option"
    assert argdef1.option == "--option"
    assert argdef1.mult == MultDef(0, 1)
    assert argdef1.type == "str"
    assert len(argdef1.extra_defs) == 0

    assert subcmd1_tmpl_2.key == "_subcommand_templ_2"
    assert subcmd1_tmpl_2.defpath == "/MyCLI/command1/_subcommand_templ_2"
    assert subcmd1_tmpl_2.is_template
    assert subcmd1_tmpl_2.deflevel == 2
    assert len(subcmd1_tmpl_2.arguments) == 2
    argdef2 = subcmd1_tmpl_2.arguments[0]
    assert argdef2.key == "flag_option"
    assert argdef2.defpath == "/MyCLI/command1/_subcommand_templ_2/flag_option"
    assert argdef2.option == "--flag"
    assert argdef2.is_flag
    assert argdef2.default == False
    argdef3 = subcmd1_tmpl_2.arguments[1]
    assert argdef3.key == "choice_option"
    assert argdef3.defpath == "/MyCLI/command1/_subcommand_templ_2/choice_option"
    assert argdef3.option == "--choice"
    assert argdef3.mult == MultDef(0, 1)
    assert argdef3.type == "str"
    assert argdef3.choices == ["a", "b", "c"]
    assert argdef3.default == "a"
    assert len(argdef3.extra_defs) == 0

    assert subcmd1_1.key == "subcommand1_1"
    assert subcmd1_1.defpath == "/MyCLI/command1/subcommand1_1"
    assert subcmd1_1.deflevel == 2
    assert subcmd1_1.help == "HELP of subcommand1_1"
    assert subcmd1_1.inherit_from == ["*"]
    assert len(subcmd1_1.arguments) == 0
    assert subcmd1_2.key == "subcommand1_2"
    assert subcmd1_2.defpath == "/MyCLI/command1/subcommand1_2"
    assert subcmd1_2.deflevel == 2
    assert subcmd1_2.help == "HELP of subcommand1_2"
    assert subcmd1_2.inherit_from == ["_subcommand_templ_1", "_subcommand_templ_2"]
    assert len(subcmd1_2.arguments) == 0
    assert subcmd1_3.key == "subcommand1_3"
    assert subcmd1_3.defpath == "/MyCLI/command1/subcommand1_3"
    assert subcmd1_3.deflevel == 2
    assert subcmd1_3.help == "HELP of subcommand1_3"
    assert subcmd1_3.inherit_from == ["_subcommand_templ_2"]
    assert len(subcmd1_3.arguments) == 0
    assert subcmd1_4.key == "subcommand1_4"
    assert subcmd1_4.defpath == "/MyCLI/command1/subcommand1_4"
    assert subcmd1_4.deflevel == 2
    assert subcmd1_4.help == "HELP of subcommand1_4"
    assert subcmd1_4.inherit_from == []
    assert len(subcmd1_4.arguments) == 0


    assert not cmd2.is_template
    assert cmd2.key == "command2"
    assert cmd2.defpath == "/MyCLI/command2"
    assert cmd2.help == "HELP of command2"
    assert len(cmd2.subcommands) == 3
    subcmd2_0, subcmd2_1, subcmd2_2 = cmd2.subcommands
    assert subcmd2_0.key == "_subcommand2"
    assert subcmd2_0.defpath == "/MyCLI/command2/_subcommand2"
    assert subcmd2_0.is_template
    assert subcmd2_0.deflevel == 2
    assert len(subcmd2_0.arguments) == 4
    argdef0 = subcmd2_0.arguments[0]
    assert argdef0.key == "positional_param2"
    assert argdef0.defpath == "/MyCLI/command2/_subcommand2/positional_param2"
    assert argdef0.option == None
    assert argdef0.mult == MultDef(1, 1)
    assert argdef0.type == "str"
    assert argdef0.spec_type == SpecTypeDef("path")
    assert len(argdef0.extra_defs) == 0
    argdef1 = subcmd2_0.arguments[1]
    assert argdef1.key == "optional_option2"
    assert argdef1.defpath == "/MyCLI/command2/_subcommand2/optional_option2"
    assert argdef1.option == "--option"
    assert argdef1.mult == MultDef(0, 1)
    assert argdef1.type == "str"
    assert len(argdef1.extra_defs) == 0
    argdef2 = subcmd2_0.arguments[2]
    assert argdef2.key == "flag_option2"
    assert argdef2.defpath == "/MyCLI/command2/_subcommand2/flag_option2"
    assert argdef2.option == "--flag"
    assert argdef2.is_flag
    assert argdef2.default == False
    argdef3 = subcmd2_0.arguments[3]
    assert argdef3.key == "choice_option2"
    assert argdef3.defpath == "/MyCLI/command2/_subcommand2/choice_option2"
    assert argdef3.option == "--choice"
    assert argdef3.mult == MultDef(0, 1)
    assert argdef3.type == "str"
    assert argdef3.choices == ["a", "b", "c"]
    assert argdef3.default == "a"
    assert len(argdef3.extra_defs) == 0

    assert subcmd2_1.key == "subcommand2_1"
    assert subcmd2_1.defpath == "/MyCLI/command2/subcommand2_1"
    assert subcmd2_1.deflevel == 2
    assert subcmd2_1.help == "HELP of subcommand2_1"
    assert len(subcmd2_1.arguments) == 0
    assert subcmd2_2.key == "subcommand2_2"
    assert subcmd2_2.defpath == "/MyCLI/command2/subcommand2_2"
    assert subcmd2_2.deflevel == 2
    assert subcmd2_2.help == "HELP of subcommand2_2"
    assert len(subcmd2_2.arguments) == 0


    assert not cmd3.is_template
    assert cmd3.key == "command3"
    assert cmd3.defpath == "/MyCLI/command3"
    assert cmd3.help == "HELP of command3"
    assert cmd3.subcommands == []
    assert cmd3.arguments == []

    assert not cmd4.is_template
    assert cmd4.key == "command4"
    assert cmd4.defpath == "/MyCLI/command4"
    assert cmd4.help == "HELP of command4"
    assert cmd4.subcommands == []
    assert cmd4.arguments == []
    assert cmd4.inherit_from == ["/MyCLI/command1/_subcommand_templ_1"]
    assert cmd4.bind == {"positional_param1": "fixed4", "optional_option": "fixed_option4"}

    nodes = list(result.iter_all_nodes())
    assert len(nodes) == 22


def test_cli_def_parser_include(include_base_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(include_base_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.help == "HELP", result
    assert result.include == ["cli_def_simple.toml"]

def test_cli_def_parser_include_cmd(include_base_cmd_cli_def_path):
    parser = CliDefParser()
    result = parser.parse_from_toml(include_base_cmd_cli_def_path)
    assert result is not None
    assert isinstance(result, CliDef)
    assert result.help == "HELP", result
    assert result.include == [
        "cli_def_include_cmd1.toml",
        "cli_def_include_cmd2.toml"
    ]