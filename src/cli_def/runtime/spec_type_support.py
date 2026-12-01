# cli_def/runtime/spec_type_support.py
"""
Support for spec_type validation in runtime execution.
This module provides hooks for CliDispatcher and other runtime components.
"""
from __future__ import annotations
from typing import Any, Optional
import logging

from ..core.models import (
    ResolvedArgumentDef,
    ResolvedCliDef,
    ResolvedCliDefNode,
    get_spec_type_registry,
)
from ..core.models.spec_type import IntegerChoices, SpecTypeValidationMode
from .dispatcher import PreDispatchError
from .event import CliEvent


def validate_argument_spec_types(
    event: CliEvent,
    registry_override: Optional[Any] = None,
    *,
    mode: SpecTypeValidationMode = "strict",
) -> dict[str, str]:
    """
    Validate argument values against their spec_type definitions.
    
    Args:
        event: The CLI event containing parameters to validate
        registry_override: Optional custom SpecTypeRegistry (defaults to global)
        mode: Whether to reject or warn about unregistered spec types
    
    Returns:
        Dictionary mapping parameter keys to error messages (empty if no errors)
    """
    if mode not in ("strict", "permissive"):
        raise ValueError(f"Unknown spec type validation mode: {mode!r}")
    registry = registry_override if registry_override is not None else get_spec_type_registry()
    errors: dict[str, str] = {}
    
    command = event.command
    if command is None:
        return errors

    node = command
    while isinstance(node, ResolvedCliDefNode) and node.parent is not None:
        node = node.parent
    spec_types = node.spec_types if isinstance(node, ResolvedCliDef) else {}
    spec_type_validators = node.spec_type_validators if isinstance(node, ResolvedCliDef) else {}
    for name in spec_types:
        if registry.has(name):
            raise ValueError(f"Duplicate spec type: {name!r} in TOML and registry")
    
    for arg_def in command.arguments:
        spec_type = arg_def.spec_type
        if spec_type is None:
            continue
        spec_type_name = spec_type.key
        
        param_key = arg_def.key
        value_key = param_key
        if value_key not in event.params and isinstance(arg_def, ResolvedArgumentDef):
            value_key = arg_def.get_dest() or param_key
        if value_key not in event.params:
            continue
        
        param_value = event.params[value_key]
        is_repeatable_option = (
            isinstance(arg_def, ResolvedArgumentDef)
            and bool(arg_def.option) and not arg_def.is_flag
            and arg_def.get_action() == "append"
        )
        if (param_value is None and isinstance(arg_def, ResolvedArgumentDef)
                and not arg_def.has_bound_value
                and (not arg_def.is_positional or arg_def.mult.lower == 0)):
            continue
        if (isinstance(arg_def, ResolvedArgumentDef) and not arg_def.has_bound_value
                and (arg_def.mult.lower == 0 or is_repeatable_option)
                and isinstance(param_value, (list, tuple))
                and not param_value):
            continue
        
        try:
            spec = spec_type_validators.get(spec_type_name)
            if spec is not None:
                if is_repeatable_option and isinstance(param_value, (list, tuple)):
                    values = (
                        value
                        for group in param_value
                        for value in (group if isinstance(group, (list, tuple)) else (group,))
                    )
                else:
                    values = (param_value if isinstance(param_value, (list, tuple))
                              and arg_def.mult.upper != 1 else (param_value,))
                for value in values:
                    spec.validate(value)
                    if spec_type.choices is not None and arg_def.choices is not None:
                        choices = (IntegerChoices(arg_def.choices)
                                   if spec_type.base_type == "num" else arg_def.choices)
                        if value not in choices:
                            raise ValueError(f"Value {value!r} not in choices: {arg_def.choices!r}")
            elif registry.has(spec_type_name):
                registry.validate(spec_type_name, param_value)
            elif mode == "strict":
                raise ValueError(f"Unknown spec type: {spec_type_name!r}")
            else:
                logging.warning(
                    "Skipping validation for %s: unknown spec type %r",
                    param_key, spec_type_name,
                )
        except ValueError as e:
            error_msg = str(e)
            errors[param_key] = error_msg
            logging.warning(
                f"spec_type validation failed for {param_key} "
                f"({spec_type_name}): {error_msg}"
            )
    
    return errors


def default_pre_dispatch_hook(
    event: CliEvent, *, mode: SpecTypeValidationMode = "permissive"
) -> None:
    """Reject dispatch when spec_type validation reports errors."""
    try:
        errors = validate_argument_spec_types(event, mode=mode)
    except ValueError as exc:
        raise PreDispatchError(str(exc)) from exc
    if errors:
        message = "; ".join(f"{key}: {error}" for key, error in errors.items())
        raise PreDispatchError(f"spec_type validation failed: {message}")


def empty_pre_dispatch_hook(_event: CliEvent) -> None:
    """Disable the default pre-dispatch validation."""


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
        spec_type = arg_def.spec_type
        if spec_type is None:
            continue
        
        param_key = arg_def.key
        if param_key not in transformed:
            continue
        
        param_value = transformed[param_key]
        
        # Transform the value - this may raise ValueError
        try:
            transformed[param_key] = registry.validate(spec_type.key, param_value)
        except ValueError as e:
            raise ValueError(
                f"spec_type validation failed for {param_key} "
                f"({spec_type.key}): {e}"
            ) from e
    
    return transformed
