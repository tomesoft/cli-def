# cli_def/runtime/init.py
# package marker

from .runner import CliRunner
from .dispatcher import CliDispatcher, PreDispatchError
from .event import CliEvent
from .session import (
    CliSession,
    SpecTypeCompletionContext,
    SpecTypeCompletion,
    SpecTypeCompleter,
)
from .context import CliRuntimeContext
from .handler_support import cli_def_handler # decorator support
from .result import CliHandlerResult, CliResult, CliHandlerResultKind
from .spec_type_support import (
    default_pre_dispatch_hook,
    empty_pre_dispatch_hook,
    validate_argument_spec_types,
    transform_argument_values,
)
from ..core.parser import ParamsView

__all__ = [
    "CliRunner",
    "CliDispatcher",
    "PreDispatchError",
    "CliEvent",
    "CliSession",
    "SpecTypeCompletionContext",
    "SpecTypeCompletion",
    "SpecTypeCompleter",
    "CliRuntimeContext",
    "cli_def_handler",
    "CliHandlerResult",
    "CliHandlerResultKind",
    "CliResult",
    "default_pre_dispatch_hook",
    "empty_pre_dispatch_hook",
    "validate_argument_spec_types",
    "transform_argument_values",
    "ParamsView",
]