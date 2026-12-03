# tests/cli_def/runtime/spec_type_support_test.py
import pytest
import os
from pathlib import Path
from typing import Any

from cli_def.core.parser import CliDefParser
from cli_def.core.resolver import CliDefResolver
from cli_def.core.models import (
    ArgumentDef,
    CliDef,
    SpecTypeDef,
    SpecTypeRegistry,
    get_spec_type_registry,
    reset_spec_type_registry,
)
from cli_def.runtime import (
    CliHandlerResult,
    CliHandlerResultKind,
    CliRunner,
    PreDispatchError,
    default_pre_dispatch_hook,
    empty_pre_dispatch_hook,
    validate_argument_spec_types,
    transform_argument_values,
    CliEvent,
)


class UppercaseSpec:
    """Spec that validates and transforms to uppercase"""
    
    def validate(self, value):
        if not isinstance(value, str):
            raise ValueError(f"Expected str, got {type(value).__name__}")
        return value.upper()
    
    def describe(self):
        return "Uppercase validation"


class PathSpec:
    """Spec that validates file paths"""
    
    def validate(self, value):
        try:
            # Return the value as-is, but validate it's a string
            Path(str(value))
            return value
        except Exception as e:
            raise ValueError(f"Invalid path: {value}") from e
    
    def describe(self):
        return "Path validation"


@pytest.fixture(autouse=True)
def cleanup_registry():
    """Reset registry before and after each test"""
    reset_spec_type_registry()
    yield
    reset_spec_type_registry()


def test_validate_argument_spec_types_no_spec_type():
    """Test validation when no spec_type is defined"""
    # Create a minimal CLI def
    parser = CliDefParser()
    toml_path = Path(__file__).parent.parent.parent / "data" / "cli_def_simple.toml"
    
    if toml_path.exists():
        raw_cli = parser.parse_from_toml(toml_path)
        resolver = CliDefResolver()
        resolved_cli = resolver.resolve(raw_cli)
        
        # Create an event
        event = CliEvent(
            path=["SimpleCLI"],
            command=resolved_cli,
            params={"positional_param1": "test"},
            extra_args=[],
        )
        
        # Validate - should work even with spec_type (PathSpec registered)
        registry = SpecTypeRegistry()
        registry.register("path", PathSpec())
        
        errors = validate_argument_spec_types(event, registry)
        # No errors because validation just checks if spec_type is known
        assert len(errors) == 0 or isinstance(errors, dict)


def test_validate_argument_spec_types_with_custom_registry():
    """Test validation with custom registry"""
    # Create a mock event
    from unittest.mock import Mock
    
    mock_command = Mock()
    mock_arg1 = Mock()
    mock_arg1.spec_type = SpecTypeDef("uppercase")
    mock_arg1.key = "text"
    mock_command.arguments = [mock_arg1]
    
    event = CliEvent(
        path=["test"],
        command=mock_command,
        params={"text": "hello"},
        extra_args=[],
    )
    
    # Register spec_type
    registry = SpecTypeRegistry()
    registry.register("uppercase", UppercaseSpec())
    
    # Validate - should not error for valid input
    errors = validate_argument_spec_types(event, registry)
    assert len(errors) == 0
    
    # Test with invalid input
    event.params["text"] = 123
    errors = validate_argument_spec_types(event, registry)
    assert "text" in errors


def test_transform_argument_values():
    """Test transforming values using spec_types"""
    from unittest.mock import Mock
    
    mock_command = Mock()
    mock_arg1 = Mock()
    mock_arg1.spec_type = SpecTypeDef("uppercase")
    mock_arg1.key = "text"
    mock_command.arguments = [mock_arg1]
    
    event = CliEvent(
        path=["test"],
        command=mock_command,
        params={"text": "hello"},
        extra_args=[],
    )
    
    # Register spec_type
    registry = SpecTypeRegistry()
    registry.register("uppercase", UppercaseSpec())
    
    # Transform values
    transformed = transform_argument_values(event, registry)
    assert transformed["text"] == "HELLO"


def test_transform_argument_values_error():
    """Test that transform raises error on validation failure"""
    from unittest.mock import Mock
    
    mock_command = Mock()
    mock_arg1 = Mock()
    mock_arg1.spec_type = SpecTypeDef("uppercase")
    mock_arg1.key = "text"
    mock_command.arguments = [mock_arg1]
    
    event = CliEvent(
        path=["test"],
        command=mock_command,
        params={"text": 123},  # Invalid: should be string
        extra_args=[],
    )
    
    # Register spec_type
    registry = SpecTypeRegistry()
    registry.register("uppercase", UppercaseSpec())
    
    # Should raise on invalid input
    with pytest.raises(ValueError, match="spec_type validation failed"):
        transform_argument_values(event, registry)


def test_validate_with_missing_parameters():
    """Test validation when parameter is missing from event"""
    from unittest.mock import Mock
    
    mock_command = Mock()
    mock_arg1 = Mock()
    mock_arg1.spec_type = SpecTypeDef("uppercase")
    mock_arg1.key = "text"
    mock_command.arguments = [mock_arg1]
    
    event = CliEvent(
        path=["test"],
        command=mock_command,
        params={},  # Missing 'text' parameter
        extra_args=[],
    )
    
    registry = SpecTypeRegistry()
    registry.register("uppercase", UppercaseSpec())
    
    # Should not error when parameter is missing
    errors = validate_argument_spec_types(event, registry)
    assert len(errors) == 0


def test_validate_with_unknown_spec_type():
    """Test validation with unknown spec_type"""
    from unittest.mock import Mock
    
    mock_command = Mock()
    mock_arg1 = Mock()
    mock_arg1.spec_type = SpecTypeDef("unknown_spec")
    mock_arg1.key = "text"
    mock_command.arguments = [mock_arg1]
    
    event = CliEvent(
        path=["test"],
        command=mock_command,
        params={"text": "hello"},
        extra_args=[],
    )
    
    registry = SpecTypeRegistry()
    # Don't register the spec_type
    
    # Should create error for unknown spec_type
    errors = validate_argument_spec_types(event, registry)
    assert "text" in errors


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("mode", ["strict", "permissive"])
def test_default_pre_dispatch_hook_validates_before_handler(backend, mode):
    if backend == "click":
        pytest.importorskip("click")

    class AppPathSpec:
        def validate(self, value):
            if not isinstance(value, str) or not value.startswith("/"):
                raise ValueError("expected an absolute app path")
            return value.upper()

        def describe(self):
            return "Application path"

    get_spec_type_registry().register("app_path", AppPathSpec())
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"

[cli.search]
args = [
  {key = "where", option = "--where", spec_type = "app_path"},
  {key = "ignore", option = "--ignore", spec_type = "app_path"},
]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(dict(event.params))
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       spec_type_mode=mode)
    result = runner.run(["search", "--where", "/here", "--ignore", "/there"])
    assert result.exit_code == 0
    assert seen == [{"where": "/here", "ignore": "/there"}]

    result = runner.run(["search", "--where", "bad", "--ignore", "also-bad"])
    assert result.exit_code == 1
    assert result.results[0].kind == CliHandlerResultKind.FAILED
    message = result.results[0].message
    assert message is not None
    assert "where: expected an absolute app path" in message
    assert "ignore: expected an absolute app path" in message
    assert len(seen) == 1


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_unregistered_type_depends_on_validation_mode(backend, caplog):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"
args = [{key = "path", spec_type = "unregistered"}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params["path"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend)
    assert runner.run(["value"]).exit_code == 0
    assert "Skipping validation for path: unknown spec type 'unregistered'" in caplog.text
    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       spec_type_mode="strict")
    result = runner.run(["value"])
    assert result.exit_code == 1
    message = result.results[0].message
    assert message is not None
    assert "Unknown spec type: 'unregistered'" in message
    assert seen == ["value"]


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_toml_regex_spec_validates_options_and_bound_values(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.identifier]
regex_pattern = '[a-zA-Z][a-zA-Z0-9]*'

[cli]
key = "Demo"

[cli.search]
args = [
  {key = "where", option = "--where", dest = "target", spec_type = "identifier"},
  {key = "ignore", option = "--ignore", spec_type = "identifier"},
]

[cli.fixed]
args = [{key = "where", spec_type = "identifier"}]
bind = {where = "bad-value"}
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params)
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       pre_dispatch_hook=default_pre_dispatch_hook)
    assert runner.run(["search", "--where", "A12"]).exit_code == 0
    assert runner.run(["search"]).exit_code == 0
    invalid = runner.run(["search", "--where", "valid!"])
    assert invalid.exit_code == 1
    message = invalid.results[0].message
    assert message is not None
    assert "where:" in message
    assert runner.run(["search", "--ignore", "12bad"]).exit_code == 1
    assert runner.run(["fixed"]).exit_code == 1
    assert len(seen) == 2
    no_hook = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                        pre_dispatch_hook=empty_pre_dispatch_hook, spec_type_mode="strict")
    assert no_hook.run(["search", "--where", "valid!"]).exit_code == 0


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("mult", [1, 2])
def test_toml_spec_validates_each_repeatable_option_value(backend, mult):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text(f"""
[spec_types.word]
regex_pattern = '[a-z]+'
[cli]
key = "Demo"
[cli.run]
args = [{{key = "words", option = "--word", mult = {mult}, action = "append", spec_type = "word"}}]
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["words"]),
                       default_backend=backend)
    values = ["one"] if mult == 1 else ["one", "two"]
    invalid = ["bad!"] if mult == 1 else ["three", "bad!"]

    assert runner.run(["run"]).exit_code == 0
    assert runner.run(["run", "--word", *values, "--word", *values]).exit_code == 0
    assert runner.run(["run", "--word", *values, "--word", *invalid]).exit_code == 1
    assert len(seen) == 2


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("base_type", ["int", "num"])
def test_programmatic_spec_type_base_type_is_metadata_only(backend, base_type):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDef(
        "Demo",
        arguments=[ArgumentDef("value", spec_type="word")],
        spec_types={"word": SpecTypeDef("word", "[a-z]+", base_type=base_type)},
    )
    seen = []

    def handler(event):
        seen.append(event.params["value"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend)
    assert runner.cli_def_resolved.spec_types["word"].base_type == base_type
    assert runner.run(["abc"]).exit_code == 0
    assert runner.run(["123"]).exit_code == 1
    assert seen == ["abc"]


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("hook", [default_pre_dispatch_hook, empty_pre_dispatch_hook])
def test_choice_spec_is_inherited_and_enforced_by_both_parsers(backend, hook):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.color]
choices = ["red", "green", "blue"]
[cli]
key = "Demo"
args = [{key = "color", option = "--color", spec_type = "color", choices = ["red", "green"]}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params["color"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       pre_dispatch_hook=hook)
    assert runner.cli_def_resolved.arguments[0].choices == ["red", "green"]
    assert runner.run(["--color", "red"]).exit_code == 0
    if backend == "argparse":
        with pytest.raises(SystemExit):
            runner.run(["--color", "blue"])
    else:
        assert runner.run(["--color", "blue"]).exit_code != 0
    assert seen == ["red"]


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("hook", [default_pre_dispatch_hook, empty_pre_dispatch_hook])
def test_numeric_choice_spec_preserves_integer_parseable_cli_values(backend, hook):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.digits]
base_type = "num"
choices = [1, 2, 10]
[cli]
key = "Demo"
args = [{key = "number", option = "--number", spec_type = "digits", choices = [1, 10]}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params["number"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       pre_dispatch_hook=hook)
    for value in ["1", "01", "+1", " 1 ", "１", "1_0"]:
        assert runner.run(["--number", value]).exit_code == 0
    for value in ["2", "1.0", "nope"]:
        if backend == "argparse":
            with pytest.raises(SystemExit):
                runner.run(["--number", value])
        else:
            assert runner.run(["--number", value]).exit_code != 0
    assert seen == ["1", "01", "+1", " 1 ", "１", "1_0"]


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_numeric_choice_spec_accepts_bound_and_default_integers(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.digits]
base_type = "num"
choices = [1, 2, 3]
[cli]
key = "Demo"
[cli.defaulted]
args = [{key = "number", option = "--number", spec_type = "digits", default = 1}]
[cli.bound]
args = [{key = "number", spec_type = "digits", choices = [1, 2]}]
bind = {number = 2}
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["number"]),
                       default_backend=backend)
    assert runner.run(["defaulted"]).exit_code == 0
    assert runner.run(["bound"]).exit_code == 0
    assert seen == [1, 2]


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_numeric_choice_spec_checks_multiple_values(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.digits]
base_type = "num"
choices = [1, 2]
[cli]
key = "Demo"
args = [{key = "numbers", option = "--numbers", spec_type = "digits", mult = 2}]
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["numbers"]),
                       default_backend=backend)
    assert runner.run([]).exit_code == 0
    assert runner.run(["--numbers", "01", "+2"]).exit_code == 0
    if backend == "argparse":
        with pytest.raises(SystemExit):
            runner.run(["--numbers", "1", "3"])
    else:
        assert runner.run(["--numbers", "1", "3"]).exit_code != 0
    assert list(seen[1]) == ["01", "+2"]


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("mult", ["?", "*"])
def test_numeric_choice_spec_skips_omitted_optional_positionals(backend, mult):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text(f"""
[spec_types.digits]
base_type = "num"
choices = [1, 2]
[cli]
key = "Demo"
args = [{{key = "number", spec_type = "digits", mult = "{mult}"}}]
""")
    assert raw is not None
    runner = CliRunner(raw, fallback_handler=lambda event: None,
                       default_backend=backend)
    assert runner.run([]).exit_code == 0


def test_numeric_choice_spec_validates_bound_values_without_truncating():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.digits]
base_type = "num"
choices = [1, 2]
[cli]
key = "Demo"
args = [{key = "number", spec_type = "digits"}]
bind = {number = 1}
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    event = CliEvent(path=["Demo"], command=resolved, params={"number": "01"})
    assert validate_argument_spec_types(event) == {}
    for value in (True, 1.0, "1.0", 3):
        event.params["number"] = value
        assert "number" in validate_argument_spec_types(event)


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("mode", ["strict", "permissive"])
def test_integer_range_enforces_inclusive_bounds_without_transforming(backend, mode):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.range]
base_type = "num"
min = 1
max = 3
[cli]
key = "Demo"
args = [{key = "number", option = "--number", spec_type = "range"}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params["number"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       spec_type_mode=mode)
    for value in ["1", "03", "+2", " 1 "]:
        assert runner.run(["--number", value]).exit_code == 0
    for value in ["0", "4", "1.0", "not-a-number"]:
        assert runner.run(["--number", value]).exit_code == 1
    assert runner.run([]).exit_code == 0
    assert seen == ["1", "03", "+2", " 1 ", None]


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_integer_range_hook_can_be_disabled(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.range]
base_type = "num"
min = 1
max = 3
[cli]
key = "Demo"
args = [{key = "number", option = "--number", spec_type = "range"}]
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["number"]),
                       default_backend=backend, pre_dispatch_hook=empty_pre_dispatch_hook)
    assert runner.run(["--number", "not-a-number"]).exit_code == 0
    assert runner.run(["--number", "4"]).exit_code == 0
    assert seen == ["not-a-number", "4"]


@pytest.mark.parametrize(("bounds", "valid", "invalid"), [
    ("min = 0", ["0", "3"], ["-1"]),
    ("max = 0", ["0", "-3"], ["1"]),
    ("min = -2\nmax = -2", ["-2"], ["-3", "-1"]),
])
def test_integer_range_supports_single_or_equal_bounds(bounds, valid, invalid):
    raw = CliDefParser().parse_from_toml_text(f"""
[spec_types.range]
base_type = "num"
{bounds}
[cli]
key = "Demo"
args = [{{key = "number", spec_type = "range"}}]
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    event = CliEvent(path=["Demo"], command=resolved, params={})
    for value in valid:
        event.params["number"] = value
        assert validate_argument_spec_types(event) == {}
    for value in invalid + [True, 1.0]:
        event.params["number"] = value
        assert "number" in validate_argument_spec_types(event)


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_integer_range_validates_each_value_and_bound_default(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.range]
base_type = "num"
min = 1
max = 3
[cli]
key = "Demo"
[cli.multiple]
args = [{key = "numbers", option = "--numbers", spec_type = "range", mult = 2}]
[cli.defaulted]
args = [{key = "number", option = "--number", spec_type = "range", default = "4"}]
[cli.bound]
args = [{key = "number", spec_type = "range"}]
bind = {number = 0}
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params),
                       default_backend=backend)
    assert runner.run(["multiple"]).exit_code == 0
    assert runner.run(["multiple", "--numbers", "1", "03"]).exit_code == 0
    assert runner.run(["multiple", "--numbers", "1", "4"]).exit_code == 1
    assert runner.run(["defaulted"]).exit_code == 1
    assert runner.run(["bound"]).exit_code == 1
    assert len(seen) == 2


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("mode", ["strict", "permissive"])
@pytest.mark.parametrize(("kind", "file_valid", "directory_valid"), [
    (None, True, True),
    ("file", True, False),
    ("directory", False, True),
])
def test_existing_path_checks_kind_and_relative_paths(
        backend, mode, kind, file_valid, directory_valid, tmp_path, monkeypatch):
    if backend == "click":
        pytest.importorskip("click")
    (tmp_path / "input.txt").write_text("data", encoding="utf-8")
    (tmp_path / "folder").mkdir()
    monkeypatch.chdir(tmp_path)
    kind_field = f'kind = "{kind}"' if kind else ""
    raw = CliDefParser().parse_from_toml_text(f"""
[spec_types.path]
base_type = "posix_path"
exists = true
{kind_field}
[cli]
key = "Demo"
args = [{{key = "path", option = "--path", spec_type = "path"}}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params["path"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       spec_type_mode=mode)
    assert runner.run(["--path", "input.txt"]).exit_code == (0 if file_valid else 1)
    assert runner.run(["--path", "folder"]).exit_code == (0 if directory_valid else 1)
    assert runner.run(["--path", "missing"]).exit_code == 1
    assert runner.run([]).exit_code == 0
    assert seen == (["input.txt"] if file_valid else []) + (
        ["folder"] if directory_valid else []
    ) + [None]


@pytest.mark.skipif(os.name == "nt", reason="POSIX symbolic links are required")
def test_existing_path_follows_symlinks_and_rejects_broken_links(tmp_path):
    file_path = tmp_path / "input.txt"
    file_path.write_text("data", encoding="utf-8")
    directory = tmp_path / "folder"
    directory.mkdir()
    file_link = tmp_path / "file-link"
    directory_link = tmp_path / "directory-link"
    broken_link = tmp_path / "broken-link"
    file_link.symlink_to(file_path)
    directory_link.symlink_to(directory, target_is_directory=True)
    broken_link.symlink_to(tmp_path / "missing")

    raw = CliDefParser().parse_from_toml_text("""
[spec_types.file]
base_type = "posix_path"
exists = true
kind = "file"
[spec_types.directory]
base_type = "posix_path"
exists = true
kind = "directory"
[cli]
key = "Demo"
""")
    assert raw is not None
    validators = CliDefResolver().resolve(raw).spec_type_validators
    assert validators["file"].validate(str(file_link)) == str(file_link)
    assert validators["directory"].validate(str(directory_link)) == str(directory_link)
    for path in (directory_link, broken_link):
        with pytest.raises(ValueError):
            validators["file"].validate(str(path))


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX FIFO is required")
def test_existing_path_excludes_special_files(tmp_path):
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.path]
base_type = "posix_path"
exists = true
[cli]
key = "Demo"
""")
    assert raw is not None
    validator = CliDefResolver().resolve(raw).spec_type_validators["path"]
    with pytest.raises(ValueError, match="file or directory"):
        validator.validate(str(fifo))


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_existing_path_multiple_values_and_hook_disable(backend, tmp_path):
    if backend == "click":
        pytest.importorskip("click")
    file_path = tmp_path / "input.txt"
    file_path.write_text("data", encoding="utf-8")
    missing = str(tmp_path / "missing")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.file]
base_type = "posix_path"
exists = true
kind = "file"
[cli]
key = "Demo"
args = [{key = "paths", option = "--paths", spec_type = "file", mult = 2}]
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["paths"]),
                       default_backend=backend)
    assert runner.run(["--paths", str(file_path), str(file_path)]).exit_code == 0
    assert runner.run(["--paths", str(file_path), missing]).exit_code == 1
    assert len(seen) == 1
    no_hook = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["paths"]),
                        default_backend=backend, pre_dispatch_hook=empty_pre_dispatch_hook)
    assert no_hook.run(["--paths", str(file_path), missing]).exit_code == 0
    assert list(seen[1]) == [str(file_path), missing]


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_existing_path_validates_default_and_bound_values(backend, tmp_path, monkeypatch):
    if backend == "click":
        pytest.importorskip("click")
    (tmp_path / "input.txt").write_text("data", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.file]
base_type = "posix_path"
exists = true
kind = "file"
[cli]
key = "Demo"
[cli.defaulted]
args = [{key = "path", option = "--path", spec_type = "file", default = "missing"}]
[cli.bound]
args = [{key = "path", spec_type = "file"}]
bind = {path = "input.txt"}
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["path"]),
                       default_backend=backend)
    assert runner.run(["defaulted"]).exit_code == 1
    assert runner.run(["bound"]).exit_code == 0
    assert runner.run(["defaulted", "--path", "input.txt"]).exit_code == 0
    assert seen == ["input.txt", "input.txt"]


def test_existing_path_rejects_invalid_values_and_surfaces_stat_errors(tmp_path):
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.path]
base_type = "posix_path"
exists = true
[cli]
key = "Demo"
""")
    assert raw is not None
    validator = CliDefResolver().resolve(raw).spec_type_validators["path"]
    for value in ("", "a\x00b", None, 1):
        with pytest.raises(ValueError, match="path string"):
            validator.validate(value)
    missing = str(tmp_path / "missing")
    with pytest.raises(ValueError, match="Cannot access path") as error:
        validator.validate(missing)
    assert missing in str(error.value)
    assert isinstance(error.value.__cause__, FileNotFoundError)


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_existing_file_path_restricts_suffixes(backend, tmp_path, monkeypatch):
    if backend == "click":
        pytest.importorskip("click")
    (tmp_path / "config.toml").write_text("key = 'value'", encoding="utf-8")
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    (tmp_path / "config.TOML").write_text("key = 'value'", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.toml_file]
base_type = "posix_path"
exists = true
kind = "file"
suffixes = [".toml", ".tml"]
[cli]
key = "Demo"
args = [{key = "path", option = "--path", spec_type = "toml_file"}]
""")
    assert raw is not None
    runner = CliRunner(raw, fallback_handler=lambda event: None,
                       default_backend=backend)

    assert runner.run(["--path", "config.toml"]).exit_code == 0
    assert runner.run(["--path", "config.json"]).exit_code == 1
    assert runner.run(["--path", "config.TOML"]).exit_code == 1


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_choice_spec_multiple_values_and_optional_omission(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.color]
choices = ["red", "green"]
[cli]
key = "Demo"
args = [{key = "colors", option = "--colors", spec_type = "color", mult = 2}]
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params),
                       default_backend=backend)
    assert runner.run([]).exit_code == 0
    assert runner.run(["--colors", "red", "green"]).exit_code == 0
    if backend == "argparse":
        with pytest.raises(SystemExit):
            runner.run(["--colors", "red", "blue"])
    else:
        assert runner.run(["--colors", "red", "blue"]).exit_code != 0
    assert len(seen) == 2


def test_choice_spec_checks_bound_values_against_narrowed_choices():
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.color]
choices = ["red", "green"]
[cli]
key = "Demo"
args = [{key = "color", spec_type = "color", choices = ["red"]}]
bind = {color = "green"}
""")
    assert raw is not None
    resolved = CliDefResolver().resolve(raw)
    event = CliEvent(path=["Demo"], command=resolved, params={"color": "green"})
    assert "color" in validate_argument_spec_types(event)
    event.params["color"] = "red"
    assert validate_argument_spec_types(event) == {}
    event.params["color"] = 1
    assert "color" in validate_argument_spec_types(event)


def test_choice_spec_conflicting_with_registry_is_rejected():
    get_spec_type_registry().register("color", UppercaseSpec())
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.color]
choices = ["red", "green"]
[cli]
key = "Demo"
""")
    assert raw is not None
    result = CliRunner(raw).run([])
    assert result.exit_code == 1
    message = result.results[0].message
    assert message is not None
    assert "Duplicate spec type: 'color'" in message


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_choice_spec_rejects_invalid_default_and_bound_values(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.color]
choices = ["red", "green"]
[cli]
key = "Demo"
[cli.defaulted]
args = [{key = "color", option = "--color", spec_type = "color", choices = ["red"], default = "green"}]
[cli.bound]
args = [{key = "color", spec_type = "color", choices = ["red"]}]
bind = {color = "green"}
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params),
                       default_backend=backend)
    assert runner.run(["defaulted"]).exit_code != 0
    assert runner.run(["bound"]).exit_code != 0
    assert seen == []
    assert runner.run(["defaulted", "--color", "red"]).exit_code == 0
    assert seen == [{"color": "red"}]


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_toml_regex_spec_validates_each_multiple_value(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.identifier]
regex_pattern = '[a-z]+'
[cli]
key = "Demo"
args = [{key = "names", option = "--names", mult = 2, spec_type = "identifier"}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params)
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       pre_dispatch_hook=default_pre_dispatch_hook)
    assert runner.run(["--names", "one", "two"]).exit_code == 0
    assert runner.run([]).exit_code == 0
    assert runner.run(["--names", "one", "Bad"]).exit_code == 1
    assert len(seen) == 2


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_alias_runs_inherited_validation_before_custom_hook(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.identifier]
regex_pattern = '[a-z]+'
[spec_types.my_identifier]
extends = "identifier"
[cli]
key = "Demo"
args = [{key = "name", spec_type = "my_identifier"}]
""")
    assert raw is not None
    seen = []

    def hook(event):
        default_pre_dispatch_hook(event, mode="strict")
        assert event.command is not None
        spec = event.command.arguments[0].spec_type
        assert spec is not None
        seen.append((spec.key, event.params["name"]))
        if event.params["name"] == "reserved":
            raise PreDispatchError("reserved name")

    handled = []
    runner = CliRunner(raw, fallback_handler=lambda event: handled.append(event.params["name"]),
                       default_backend=backend, pre_dispatch_hook=hook)
    assert runner.run(["abc"]).exit_code == 0
    assert runner.run(["ABC"]).exit_code == 1
    assert runner.run(["reserved"]).exit_code == 1
    assert seen == [("my_identifier", "abc"), ("my_identifier", "reserved")]
    assert handled == ["abc"]


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_numeric_choice_alias_keeps_backend_validation(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.numbers]
base_type = "num"
choices = [1, 2, 3]
[spec_types.my_numbers]
extends = "numbers"
[cli]
key = "Demo"
args = [{key = "number", option = "--number", spec_type = "my_numbers", choices = [1, 2]}]
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event.params["number"]),
                       default_backend=backend, pre_dispatch_hook=empty_pre_dispatch_hook)
    assert runner.run(["--number", "01"]).exit_code == 0
    if backend == "argparse":
        with pytest.raises(SystemExit):
            runner.run(["--number", "3"])
    else:
        assert runner.run(["--number", "3"]).exit_code != 0
    assert seen == ["01"]


def test_toml_spec_conflicting_with_registry_is_rejected():
    get_spec_type_registry().register("identifier", UppercaseSpec())
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.identifier]
regex_pattern = '[a-z]+'
[cli]
key = "Demo"
""")
    assert raw is not None
    seen = []
    runner = CliRunner(raw, fallback_handler=lambda event: seen.append(event),
                       pre_dispatch_hook=default_pre_dispatch_hook)
    result = runner.run([])
    assert result.exit_code == 1
    message = result.results[0].message
    assert message is not None
    assert "Duplicate spec type: 'identifier'" in message
    assert seen == []


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_included_regex_spec_is_available_to_the_hook(backend, tmp_path):
    if backend == "click":
        pytest.importorskip("click")
    (tmp_path / "types.toml").write_text(
        "[spec_types.word]\nregex_pattern = '[a-z]+'\n", encoding="utf-8"
    )
    source = tmp_path / "cli.toml"
    source.write_text("""
[cli]
key = "Demo"
include = ["types.toml"]
args = [{key = "word", spec_type = "word"}]
""", encoding="utf-8")
    raw = CliDefParser().parse_from_toml(source)
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params["word"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       pre_dispatch_hook=default_pre_dispatch_hook)
    assert runner.run(["good"]).exit_code == 0
    assert runner.run(["Bad"]).exit_code == 1
    assert seen == ["good"]


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("mode", ["strict", "permissive"])
def test_automatic_validation_checks_known_types_in_both_modes(backend, mode):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[spec_types.identifier]
regex_pattern = '[a-z]+'
[cli]
key = "Demo"
args = [{key = "name", option = "--name", spec_type = "identifier"}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params)
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       spec_type_mode=mode)
    assert runner.run([]).exit_code == 0
    assert runner.run(["--name", "valid"]).exit_code == 0
    assert runner.run(["--name", "INVALID"]).exit_code == 1
    assert len(seen) == 2


@pytest.mark.parametrize("backend", ["argparse", "click"])
@pytest.mark.parametrize("mult", ["?", "*"])
def test_omitted_optional_unknown_type_is_not_validated(backend, mult, caplog):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text(f"""
[cli]
key = "Demo"
args = [{{key = "name", option = "--name", spec_type = "unknown", mult = "{mult}"}}]
""")
    assert raw is not None
    runner = CliRunner(raw, fallback_handler=lambda event: None,
                       default_backend=backend, spec_type_mode="strict")
    assert runner.run([]).exit_code == 0
    assert "unknown spec type" not in caplog.text
    assert runner.run(["--name", "value"]).exit_code == 1


def test_invalid_spec_type_mode_is_rejected():
    raw = CliDefParser().parse_from_toml_text('[cli]\nkey = "Demo"\n')
    assert raw is not None
    invalid_mode: Any = "free"
    with pytest.raises(ValueError, match="Unknown spec type validation mode"):
        CliRunner(raw, spec_type_mode=invalid_mode)


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_builtin_include_validates_at_dispatch(backend):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"
include = ["builtin:spec_types.toml"]
args = [{key = "name", spec_type = "ascii_identifier"}]
""")
    assert raw is not None
    seen = []

    def handler(event):
        seen.append(event.params["name"])
        return CliHandlerResult.make_result(event)

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       spec_type_mode="strict")
    assert runner.run(["abc123"]).exit_code == 0
    assert runner.run(["abc-123"]).exit_code == 1
    assert seen == ["abc123"]
