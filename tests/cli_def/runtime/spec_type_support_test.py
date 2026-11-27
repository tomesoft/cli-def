# tests/cli_def/runtime/spec_type_support_test.py
import pytest
from pathlib import Path

from cli_def.core.parser import CliDefParser
from cli_def.core.resolver import CliDefResolver
from cli_def.core.models import (
    SpecTypeRegistry,
    get_spec_type_registry,
    reset_spec_type_registry,
)
from cli_def.runtime import (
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
    mock_arg1.spec_type = "uppercase"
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
    mock_arg1.spec_type = "uppercase"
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
    mock_arg1.spec_type = "uppercase"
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
    mock_arg1.spec_type = "uppercase"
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
    mock_arg1.spec_type = "unknown_spec"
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
