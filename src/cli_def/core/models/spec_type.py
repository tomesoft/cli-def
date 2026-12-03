# cli_def/core/models/spec_type.py
from __future__ import annotations
from typing import Any, Protocol, Callable, Dict, Optional, Literal, Iterable, Iterator, Mapping
from abc import ABC, abstractmethod
from dataclasses import replace
import os
import re
import stat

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


def parse_integer(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("Expected an integer")
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError("Expected an integer") from exc


class IntegerChoices:
    """Compare integer choices without changing the original input value."""

    def __init__(self, choices: Iterable[int]):
        self._choices = tuple(choices)

    def __contains__(self, value: object) -> bool:
        try:
            return parse_integer(value) in self._choices
        except ValueError:
            return False

    def __iter__(self) -> Iterator[int]:
        return iter(self._choices)

    def __len__(self) -> int:
        return len(self._choices)


class IntegerChoiceSpec:
    def __init__(self, choices: Iterable[int]):
        self.choices = IntegerChoices(choices)

    def validate(self, value: Any) -> Any:
        if value not in self.choices:
            raise ValueError(f"Expected an integer in {list(self.choices)!r}")
        return value

    def describe(self) -> str:
        return f"One of: {list(self.choices)!r}"


class IntegerRangeSpec:
    def __init__(self, minimum: int | None, maximum: int | None):
        self.minimum = minimum
        self.maximum = maximum

    def validate(self, value: Any) -> Any:
        number = parse_integer(value)
        if ((self.minimum is not None and number < self.minimum)
                or (self.maximum is not None and number > self.maximum)):
            raise ValueError(f"Expected {self.describe()}")
        return value

    def describe(self) -> str:
        if self.minimum is None:
            return f"an integer <= {self.maximum}"
        if self.maximum is None:
            return f"an integer >= {self.minimum}"
        return f"an integer between {self.minimum} and {self.maximum} (inclusive)"


class ExistingPosixPathSpec:
    def __init__(
            self,
            kind: Literal["file", "directory"] | None,
            suffixes: Iterable[str] | None = None,
            ):
        self.kind = kind
        self.suffixes = tuple(suffixes) if suffixes is not None else ()

    def validate(self, value: Any) -> str:
        if not isinstance(value, str) or not value or "\x00" in value:
            raise ValueError("Expected a non-empty path string without NUL")
        try:
            mode = os.stat(value).st_mode
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"Cannot access path {value!r}: {exc}") from exc
        if self.kind == "file":
            matches = stat.S_ISREG(mode)
        elif self.kind == "directory":
            matches = stat.S_ISDIR(mode)
        else:
            matches = stat.S_ISREG(mode) or stat.S_ISDIR(mode)
        if not matches:
            raise ValueError(f"Expected {self.describe()}: {value!r}")
        if self.suffixes and not value.endswith(self.suffixes):
            raise ValueError(
                f"Expected a path ending with one of {list(self.suffixes)!r}: {value!r}"
            )
        return value

    def describe(self) -> str:
        description = f"an existing {self.kind or 'file or directory'}"
        if self.suffixes:
            description += f" ending with one of {list(self.suffixes)!r}"
        return description


def validate_spec_type_alias(definition: SpecTypeDef) -> None:
    if not isinstance(definition.extends, str) or not definition.extends:
        raise ValueError(f"extends for spec type {definition.key!r} must be a non-empty string")
    if (definition.base_type not in (None, "any") or definition.regex_pattern is not None
            or definition.choices is not None or definition.min is not None
            or definition.max is not None or definition.exists is not None
            or definition.kind is not None or definition.suffixes is not None):
        raise ValueError(f"extends for spec type {definition.key!r} cannot be combined with other fields")


def resolve_spec_type_definitions(definitions: Mapping[str, SpecTypeDef]) -> dict[str, SpecTypeDef]:
    resolved: dict[str, SpecTypeDef] = {}
    for name, definition in definitions.items():
        if name != definition.key:
            raise ValueError(f"Spec type key {definition.key!r} does not match mapping key {name!r}")
        if definition.extends is not None:
            validate_spec_type_alias(definition)

    for name in definitions:
        path: list[str] = []
        seen: set[str] = set()
        current = name
        while current not in resolved:
            if current in seen:
                raise ValueError(f"Cyclic spec type alias: {' -> '.join(path + [current])}")
            definition = definitions.get(current)
            if definition is None:
                raise ValueError(f"Unknown spec type alias target: {current!r}")
            seen.add(current)
            path.append(current)
            if definition.extends is None:
                resolved[current] = definition
                path.pop()
                break
            current = definition.extends
        for alias in reversed(path):
            resolved[alias] = replace(resolved[current], key=alias)
            current = alias
    return {name: resolved[name] for name in definitions}


def build_spec_type_validator(definition: SpecTypeDef) -> SpecType:
    pattern, choices = definition.regex_pattern, definition.choices
    minimum, maximum = definition.min, definition.max
    has_range = minimum is not None or maximum is not None
    has_path = (
        definition.exists is not None
        or definition.kind is not None
        or definition.suffixes is not None
    )
    if sum((pattern is not None, choices is not None, has_range, has_path)) != 1:
        raise ValueError(
            f"spec type {definition.key!r} must contain exactly one of "
            "regex_pattern, choices, min/max or exists"
        )
    if has_path:
        if definition.base_type != "posix_path":
            raise ValueError(f"exists for spec type {definition.key!r} requires base_type 'posix_path'")
        if definition.exists is not True:
            raise ValueError(f"exists for spec type {definition.key!r} must be true")
        if definition.kind not in (None, "file", "directory"):
            raise ValueError(f"kind for spec type {definition.key!r} must be 'file' or 'directory'")
        if definition.suffixes is not None:
            if definition.kind != "file":
                raise ValueError(
                    f"suffixes for spec type {definition.key!r} require kind 'file'"
                )
            if not definition.suffixes:
                raise ValueError(
                    f"suffixes for spec type {definition.key!r} must be non-empty"
                )
            if any(
                not isinstance(suffix, str)
                or not suffix
                or not suffix.startswith(".")
                for suffix in definition.suffixes
            ):
                raise ValueError(
                    f"suffixes for spec type {definition.key!r} "
                    "must be non-empty strings starting with '.'"
                )
        return ExistingPosixPathSpec(definition.kind, definition.suffixes)
    if has_range:
        if definition.base_type != "num":
            raise ValueError(f"min/max for spec type {definition.key!r} require base_type 'num'")
        for bound in (minimum, maximum):
            if bound is not None and (isinstance(bound, bool) or not isinstance(bound, int)):
                raise ValueError(f"min/max for spec type {definition.key!r} must be integers")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError(f"min must not exceed max for spec type {definition.key!r}")
        return IntegerRangeSpec(minimum, maximum)
    if pattern is not None:
        if not isinstance(pattern, str):
            raise ValueError(f"regex_pattern for spec type {definition.key!r} must be a string")
        return RegexSpec(definition.key, pattern)
    if definition.base_type == "num":
        if not choices:
            raise ValueError(f"choices for spec type {definition.key!r} must be a non-empty list of integers")
        integers: list[int] = []
        for value in choices:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"choices for spec type {definition.key!r} must be a non-empty list of integers")
            integers.append(value)
        return IntegerChoiceSpec(integers)
    if not choices:
        raise ValueError(f"choices for spec type {definition.key!r} must be a non-empty list of strings")
    strings: list[str] = []
    for value in choices:
        if not isinstance(value, str):
            raise ValueError(f"choices for spec type {definition.key!r} must be a non-empty list of strings")
        strings.append(value)
    return StringChoiceSpec(strings)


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
