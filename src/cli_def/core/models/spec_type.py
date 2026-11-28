# cli_def/core/models/spec_type.py
from __future__ import annotations
from typing import Any, Protocol, Callable, Dict, Optional, Literal
from abc import ABC, abstractmethod
import re

from .common.spec_type_def import SpecTypeDef as SpecTypeDef
from .builtin_spec_types import ChoiceSpec

SpecTypeValidationMode = Literal["strict", "permissive"]


# --------------------------------------------------------------------------------
# SpecType protocol
# User applications implement this for custom validation/transformation
# --------------------------------------------------------------------------------
class SpecType(Protocol):
    """Protocol for custom specification type validators/transformers."""

    def validate(self, value: Any) -> Any:
        """
        Validate and optionally transform the value.
        
        Args:
            value: The value to validate
            
        Returns:
            Validated/transformed value
            
        Raises:
            ValueError: If validation fails
        """
        ...

    def describe(self) -> str:
        """
        Return a human-readable description of this spec type for help text.
        
        Returns:
            Description string
        """
        ...


class RegexSpec:
    """A specification that matches an entire string against a regex."""

    def __init__(self, name: str, pattern: str):
        self.name = name
        self.pattern = pattern
        try:
            self._regex = re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"Invalid regex_pattern for spec type {name!r}: {exc}") from exc

    def validate(self, value: Any) -> str:
        if not isinstance(value, str) or self._regex.fullmatch(value) is None:
            raise ValueError(f"Expected a string matching {self.pattern!r}")
        return value

    def describe(self) -> str:
        return f"Matches {self.pattern!r}"


class StringChoiceSpec(ChoiceSpec):
    """A choice validator that does not convert values to strings."""

    def validate(self, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError(f"Expected a string in {self.choices!r}")
        return super().validate(value)


def build_spec_type_validator(definition: SpecTypeDef) -> SpecType:
    pattern, choices = definition.regex_pattern, definition.choices
    if (pattern is None) == (choices is None):
        raise ValueError(
            f"spec type {definition.key!r} must contain exactly one of regex_pattern or choices"
        )
    if pattern is not None:
        if not isinstance(pattern, str):
            raise ValueError(f"regex_pattern for spec type {definition.key!r} must be a string")
        return RegexSpec(definition.key, pattern)
    if choices is None or not choices or any(not isinstance(value, str) for value in choices):
        raise ValueError(f"choices for spec type {definition.key!r} must be a non-empty list of strings")
    return StringChoiceSpec(list(choices))


# --------------------------------------------------------------------------------
# SpecTypeRegistry
# Central registry for custom spec types
# --------------------------------------------------------------------------------
class SpecTypeRegistry:
    """Registry for custom specification types."""

    def __init__(self):
        self._registry: Dict[str, SpecType] = {}

    def register(self, name: str, spec_type: SpecType) -> None:
        """
        Register a custom spec type.
        
        Args:
            name: Unique identifier for the spec type (e.g., 'PathSpec', 'URLSpec')
            spec_type: Implementation of SpecType protocol
        """
        if name in self._registry:
            raise ValueError(f"Duplicate spec type: {name!r}")
        self._registry[name] = spec_type

    def unregister(self, name: str) -> None:
        """
        Unregister a spec type.
        
        Args:
            name: Identifier of the spec type to remove
        """
        if name in self._registry:
            del self._registry[name]

    def get(self, name: str) -> Optional[SpecType]:
        """
        Get a registered spec type.
        
        Args:
            name: Identifier of the spec type
            
        Returns:
            The SpecType implementation or None if not registered
        """
        return self._registry.get(name)

    def has(self, name: str) -> bool:
        """
        Check if a spec type is registered.
        
        Args:
            name: Identifier of the spec type
            
        Returns:
            True if registered, False otherwise
        """
        return name in self._registry

    def validate(self, spec_type_name: str, value: Any) -> Any:
        """
        Validate a value using a registered spec type.
        
        Args:
            spec_type_name: Identifier of the spec type
            value: The value to validate
            
        Returns:
            Validated/transformed value
            
        Raises:
            ValueError: If the spec type is not registered or validation fails
        """
        spec_type = self.get(spec_type_name)
        if spec_type is None:
            raise ValueError(f"Unknown spec type: {spec_type_name!r}")
        return spec_type.validate(value)

    def describe(self, spec_type_name: str) -> str:
        """
        Get the description of a registered spec type.
        
        Args:
            spec_type_name: Identifier of the spec type
            
        Returns:
            Description string
            
        Raises:
            ValueError: If the spec type is not registered
        """
        spec_type = self.get(spec_type_name)
        if spec_type is None:
            raise ValueError(f"Unknown spec type: {spec_type_name!r}")
        return spec_type.describe()

    def list_registered(self) -> Dict[str, str]:
        """
        List all registered spec types with their descriptions.
        
        Returns:
            Dictionary mapping spec type names to their descriptions
        """
        return {name: spec_type.describe() for name, spec_type in self._registry.items()}


# Global registry instance
_global_registry: Optional[SpecTypeRegistry] = None


def get_spec_type_registry() -> SpecTypeRegistry:
    """
    Get or create the global spec type registry.
    
    Returns:
        The global SpecTypeRegistry instance
    """
    global _global_registry
    if _global_registry is None:
        _global_registry = SpecTypeRegistry()
    return _global_registry


def reset_spec_type_registry() -> None:
    """Reset the global registry (useful for testing)."""
    global _global_registry
    _global_registry = None
