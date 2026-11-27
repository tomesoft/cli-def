# tests/cli_def/core/models/spec_type_test.py
import pytest
from cli_def.core.models import (
    SpecType,
    SpecTypeRegistry,
    get_spec_type_registry,
    reset_spec_type_registry,
)


class SimpleSpec:
    """Simple test implementation of SpecType"""
    
    def validate(self, value):
        if not isinstance(value, str):
            raise ValueError(f"Expected str, got {type(value).__name__}")
        return value.upper()
    
    def describe(self):
        return "A simple spec type that converts to uppercase"


class PathSpec:
    """Path validation spec type"""
    
    def validate(self, value):
        from pathlib import Path
        try:
            return Path(value)
        except Exception as e:
            raise ValueError(f"Invalid path: {value}") from e
    
    def describe(self):
        return "A file path specification"


def test_spec_type_registry_register_and_get():
    """Test registering and retrieving spec types"""
    registry = SpecTypeRegistry()
    
    simple_spec = SimpleSpec()
    registry.register("SimpleSpec", simple_spec)
    
    assert registry.has("SimpleSpec")
    assert registry.get("SimpleSpec") is simple_spec
    assert not registry.has("NonExistent")
    assert registry.get("NonExistent") is None


def test_spec_type_registry_validate():
    """Test validation through registry"""
    registry = SpecTypeRegistry()
    registry.register("SimpleSpec", SimpleSpec())
    
    # Successful validation
    result = registry.validate("SimpleSpec", "hello")
    assert result == "HELLO"
    
    # Failed validation
    with pytest.raises(ValueError):
        registry.validate("SimpleSpec", 123)
    
    # Unknown spec type
    with pytest.raises(ValueError, match="Unknown spec type"):
        registry.validate("UnknownSpec", "hello")


def test_spec_type_registry_describe():
    """Test getting descriptions"""
    registry = SpecTypeRegistry()
    registry.register("SimpleSpec", SimpleSpec())
    
    description = registry.describe("SimpleSpec")
    assert "uppercase" in description.lower()
    
    with pytest.raises(ValueError, match="Unknown spec type"):
        registry.describe("UnknownSpec")


def test_spec_type_registry_list_registered():
    """Test listing all registered spec types"""
    registry = SpecTypeRegistry()
    registry.register("SimpleSpec", SimpleSpec())
    registry.register("PathSpec", PathSpec())
    
    registered = registry.list_registered()
    assert len(registered) == 2
    assert "SimpleSpec" in registered
    assert "PathSpec" in registered
    assert isinstance(registered["SimpleSpec"], str)
    assert len(registered["SimpleSpec"]) > 0


def test_spec_type_registry_unregister():
    """Test unregistering spec types"""
    registry = SpecTypeRegistry()
    registry.register("SimpleSpec", SimpleSpec())
    
    assert registry.has("SimpleSpec")
    registry.unregister("SimpleSpec")
    assert not registry.has("SimpleSpec")


def test_global_spec_type_registry():
    """Test global registry access"""
    # Reset first
    reset_spec_type_registry()
    
    registry1 = get_spec_type_registry()
    registry1.register("SimpleSpec", SimpleSpec())
    
    # Get the registry again
    registry2 = get_spec_type_registry()
    
    # Should be the same instance
    assert registry1 is registry2
    assert registry2.has("SimpleSpec")
    
    # Clean up
    reset_spec_type_registry()


def test_spec_type_registry_duplicate_registration():
    """Duplicate registrations must not replace the existing validator."""
    registry = SpecTypeRegistry()
    
    spec1 = SimpleSpec()
    spec2 = SimpleSpec()
    
    registry.register("MySpec", spec1)
    with pytest.raises(ValueError, match="Duplicate spec type"):
        registry.register("MySpec", spec2)
    
    assert registry.get("MySpec") is spec1
