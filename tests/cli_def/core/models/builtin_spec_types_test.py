# tests/cli_def/core/models/builtin_spec_types_test.py
import pytest
from pathlib import Path

from cli_def.core.models import (
    PathSpec,
    ChoiceSpec,
    IntegerSpec,
    PortSpec,
    register_builtin_spec_types,
    SpecTypeRegistry,
)


def test_path_spec_validate():
    """Test PathSpec validation"""
    spec = PathSpec()
    
    # Valid paths
    assert spec.validate("/home/user") == "/home/user"
    assert spec.validate("relative/path") == "relative/path"
    assert spec.validate("file.txt") == "file.txt"
    
    # str(None) is valid, so PathSpec accepts it
    # This is by design - PathSpec just validates the syntax


def test_path_spec_validate_empty():
    """Test PathSpec with edge cases"""
    spec = PathSpec()
    
    # Empty string is a valid (though unusual) path
    result = spec.validate("")
    assert result == ""


def test_path_spec_describe():
    """Test PathSpec description"""
    spec = PathSpec()
    desc = spec.describe()
    assert isinstance(desc, str)
    assert len(desc) > 0


def test_choice_spec_validate():
    """Test ChoiceSpec validation"""
    spec = ChoiceSpec(["a", "b", "c"])
    
    # Valid choices
    assert spec.validate("a") == "a"
    assert spec.validate("b") == "b"
    
    # Invalid choice
    with pytest.raises(ValueError, match="not in choices"):
        spec.validate("d")


def test_choice_spec_describe():
    """Test ChoiceSpec description"""
    spec = ChoiceSpec(["alpha", "beta", "gamma"])
    desc = spec.describe()
    assert "alpha" in desc
    assert "beta" in desc


def test_integer_spec_validate():
    """Test IntegerSpec validation"""
    spec = IntegerSpec()
    
    # Valid integers
    assert spec.validate(42) == 42
    assert spec.validate("42") == 42
    assert spec.validate(-10) == -10
    assert spec.validate("0") == 0
    
    # Invalid
    with pytest.raises(ValueError):
        spec.validate("not_a_number")


def test_integer_spec_describe():
    """Test IntegerSpec description"""
    spec = IntegerSpec()
    desc = spec.describe()
    assert "integer" in desc.lower()


def test_port_spec_validate():
    """Test PortSpec validation"""
    spec = PortSpec()
    
    # Valid ports
    assert spec.validate(80) == 80
    assert spec.validate("8080") == 8080
    assert spec.validate(1) == 1
    assert spec.validate(65535) == 65535
    
    # Invalid - out of range
    with pytest.raises(ValueError, match="Port must be"):
        spec.validate(0)
    with pytest.raises(ValueError, match="Port must be"):
        spec.validate(65536)
    
    # Invalid - not a number
    with pytest.raises(ValueError):
        spec.validate("not_a_port")


def test_port_spec_describe():
    """Test PortSpec description"""
    spec = PortSpec()
    desc = spec.describe()
    assert "port" in desc.lower()
    assert "1-65535" in desc


def test_register_builtin_spec_types():
    """Test registering all built-in spec types"""
    registry = SpecTypeRegistry()
    register_builtin_spec_types(registry)
    
    # Check all built-ins are registered
    assert registry.has("path")
    assert registry.has("integer")
    assert registry.has("port")
    
    # Verify they work
    result = registry.validate("path", "/some/path")
    assert result == "/some/path"
    
    result = registry.validate("integer", "42")
    assert result == 42
    
    result = registry.validate("port", "8080")
    assert result == 8080


def test_builtin_registration_rejects_duplicate_without_partial_registration():
    registry = SpecTypeRegistry()
    existing = PortSpec()
    registry.register("port", existing)

    with pytest.raises(ValueError, match="Duplicate spec type: 'port'"):
        register_builtin_spec_types(registry)

    assert registry.get("port") is existing
    assert not registry.has("path")
    assert not registry.has("integer")
