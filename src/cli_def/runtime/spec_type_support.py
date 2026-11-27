# cli_def/runtime/spec_type_support.py
"""
Support for spec_type validation in runtime execution.
This module provides hooks for CliDispatcher and other runtime components.
"""
from __future__ import annotations
from typing import Any, Mapping, Optional
import logging

from ..core.models import (
    ResolvedArgumentDef,
    get_spec_type_registry,
)
from .event import CliEvent


def validate_argument_spec_types(
    event: CliEvent,
    registry_override: Optional[Any] = None,
) -> dict[str, str]:
    """
    Validate argument values against their spec_type definitions.
    
    Args:
        event: The CLI event containing parameters to validate
        registry_override: Optional custom SpecTypeRegistry (defaults to global)
    
    Returns:
        Dictionary mapping parameter keys to error messages (empty if no errors)
    """
    registry = registry_override or get_spec_type_registry()
    errors: dict[str, str] = {}
    
    command = event.command
    if command is None:
        return errors
    
    for arg_def in command.arguments:
        if arg_def.spec_type is None:
            continue
        
        param_key = arg_def.key
        if param_key not in event.params:
            continue
        
        param_value = event.params[param_key]
        
        try:
            # Validate the value using the registered spec_type
            registry.validate(arg_def.spec_type, param_value)
        except ValueError as e:
            error_msg = str(e)
            errors[param_key] = error_msg
            logging.warning(
                f"spec_type validation failed for {param_key} "
                f"({arg_def.spec_type}): {error_msg}"
            )
    
    return errors


def transform_argument_values(
    event: CliEvent,
    registry_override: Optional[Any] = None,
) -> dict[str, Any]:
    """
    Transform argument values using their spec_type validators.
    
    This is useful for automatically converting string values to their
    proper types (e.g., string to Path object).
    
    Args:
        event: The CLI event containing parameters to transform
        registry_override: Optional custom SpecTypeRegistry (defaults to global)
    
    Returns:
        Dictionary of transformed parameters (original params if no spec_type)
    
    Raises:
        ValueError: If validation fails for any parameter
    """
    registry = registry_override or get_spec_type_registry()
    transformed: dict[str, Any] = dict(event.params)
    
    command = event.command
    if command is None:
        return transformed
    
    for arg_def in command.arguments:
        if arg_def.spec_type is None:
            continue
        
        param_key = arg_def.key
        if param_key not in transformed:
            continue
        
        param_value = transformed[param_key]
        
        # Transform the value - this may raise ValueError
        try:
            transformed[param_key] = registry.validate(arg_def.spec_type, param_value)
        except ValueError as e:
            raise ValueError(
                f"spec_type validation failed for {param_key} "
                f"({arg_def.spec_type}): {e}"
            ) from e
    
    return transformed
