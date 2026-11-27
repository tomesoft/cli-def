# cli_def/core/models/builtin_spec_types.py
"""
Built-in specification types for common use cases.
"""
from __future__ import annotations
from typing import Any
from pathlib import Path


class PathSpec:
    """
    File/directory path specification type.
    
    Validates that a value is a valid path and can be converted to Path.
    Does not check if the path exists; use existence checks in handlers.
    """
    
    def validate(self, value: Any) -> str:
        """
        Validate that the value is a valid path.
        
        Args:
            value: The value to validate
            
        Returns:
            The original value as string if valid
            
        Raises:
            ValueError: If the value cannot be converted to a path
        """
        try:
            # Try to construct a Path object to validate
            str_value = str(value)
            Path(str_value)
            return str_value
        except (TypeError, ValueError) as e:
            raise ValueError(f"Invalid path specification: {value}") from e
    
    def describe(self) -> str:
        return "File or directory path"


class ChoiceSpec:
    """
    Choice/enumeration specification type.
    
    Validates that a value is one of the allowed choices.
    """
    
    def __init__(self, choices: list[str]):
        """
        Initialize ChoiceSpec with allowed values.
        
        Args:
            choices: List of allowed choice values
        """
        self.choices = choices
    
    def validate(self, value: Any) -> str:
        """
        Validate that the value is in the allowed choices.
        
        Args:
            value: The value to validate
            
        Returns:
            The original value as string if valid
            
        Raises:
            ValueError: If the value is not in choices
        """
        str_value = str(value)
        if str_value not in self.choices:
            raise ValueError(
                f"Value {str_value!r} not in choices: {self.choices}"
            )
        return str_value
    
    def describe(self) -> str:
        return f"One of: {', '.join(self.choices)}"


class IntegerSpec:
    """
    Integer specification type.
    
    Validates that a value can be converted to an integer.
    """
    
    def validate(self, value: Any) -> int:
        """
        Validate and convert value to integer.
        
        Args:
            value: The value to validate
            
        Returns:
            The value as an integer
            
        Raises:
            ValueError: If the value cannot be converted to integer
        """
        try:
            return int(value)
        except (TypeError, ValueError) as e:
            raise ValueError(f"Invalid integer specification: {value}") from e
    
    def describe(self) -> str:
        return "An integer value"


class PortSpec:
    """
    Network port specification type.
    
    Validates that a value is a valid port number (1-65535).
    """
    
    def validate(self, value: Any) -> int:
        """
        Validate that the value is a valid port number.
        
        Args:
            value: The value to validate
            
        Returns:
            The value as an integer
            
        Raises:
            ValueError: If the value is not a valid port
        """
        try:
            port = int(value)
            if port < 1 or port > 65535:
                raise ValueError(f"Port must be between 1 and 65535, got {port}")
            return port
        except (TypeError, ValueError) as e:
            if isinstance(e, ValueError) and "Port must be" in str(e):
                raise
            raise ValueError(f"Invalid port specification: {value}") from e
    
    def describe(self) -> str:
        return "A network port number (1-65535)"


def register_builtin_spec_types(registry: Any) -> None:
    """
    Register all built-in spec types in the given registry.
    
    Args:
        registry: A SpecTypeRegistry instance
    """
    specs = (
        ("path", PathSpec()),
        ("integer", IntegerSpec()),
        ("port", PortSpec()),
    )
    for name, _ in specs:
        if registry.has(name):
            raise ValueError(f"Duplicate spec type: {name!r}")
    for name, spec in specs:
        registry.register(name, spec)
