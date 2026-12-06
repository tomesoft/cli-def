# cli_def/runtime/dispatcher.py
from __future__ import annotations
from typing import Callable, Mapping, Any, Sequence, Iterable
import importlib
import argparse
import logging
from functools import partial

from .event import CliEvent
from ..core.models import (
    ResolvedCliDef,
    ResolvedExecutableNode,
    ResolvedCommandDef,
    MultDef,
)
from ..core.models.spec_type import SpecTypeValidationMode
from ..core.parser import ArgumentParseResult

from .handler_support import get_registered_handler
from .context import CliRuntimeContext
from .result import CliHandlerResult


class PreDispatchError(Exception):
    """Abort dispatch with a user-visible error."""


# --------------------------------------------------------------------------------
# Dispatcher class
# --------------------------------------------------------------------------------
class CliDispatcher:

    def __init__(
            self,
            cli_def: ResolvedCliDef,
            fallback_handler: Callable[[CliEvent], CliHandlerResult|None]|Any = None,
            *,
            dry_run_handler: Callable[[CliEvent], CliHandlerResult|None]|Any = None,
            pre_dispatch_hook: Callable[[CliEvent], None]|None = None,
            spec_type_mode: SpecTypeValidationMode = "permissive",
        ):
        if spec_type_mode not in ("strict", "permissive"):
            raise ValueError(f"Unknown spec type validation mode: {spec_type_mode!r}")
        if pre_dispatch_hook is None:
            from .spec_type_support import default_pre_dispatch_hook
            pre_dispatch_hook = partial(default_pre_dispatch_hook, mode=spec_type_mode)
        self.cli_def : ResolvedCliDef = cli_def
        self.fallback_handler : Callable[[CliEvent], Any] = fallback_handler or type(self)._default_fallback_handler
        self._handler_cache: dict[str, Callable] = {}
        self._dry_run_handler = dry_run_handler
        self._pre_dispatch_hook = pre_dispatch_hook
        self._pre_load_entrypoints()

    @staticmethod
    def _default_fallback_handler(event: CliEvent):
        print("[fallback handler of Dispatcher]")
        print("  PATH:", event.path)
        print("  PARAMS:", event.params)
        if event.extra_args:
            print("  EXTRA:", event.extra_args)


    def _pre_load_entrypoints(self):
        entrypoints = {
            node.entrypoint for node in self.cli_def.iter_all_nodes()
            if isinstance(node, ResolvedExecutableNode) and node.entrypoint is not None
            }
        for entrypoint in entrypoints:
            self._resolve_handler_entrypoint(entrypoint)


    def dispatch(
            self,
            args: argparse.Namespace,
            extra_args: Sequence[str]|None = None,
            ctx: CliRuntimeContext|None = None,
            ) -> Any: # args: argparse.Namespace
        event = self._build_event(args, extra_args=extra_args, ctx=ctx)
        return self._dispatch_event(event)

    def dispatch_parsed(
            self,
            parsed: ArgumentParseResult,
            ctx: CliRuntimeContext|None = None,
            ) -> Any:
        if not parsed.ok:
            raise ValueError("Cannot dispatch an unsuccessful parse result")
        if parsed.command is None:
            raise RuntimeError("No command found in parse result")
        command = parsed.command
        if not isinstance(command, (ResolvedCliDef, ResolvedCommandDef)):
            raise RuntimeError(f"Unsupported parsed command: {command!r}")
        event = CliEvent.create(
            path=command.get_command_sequence(),
            command=command,
            params=self._normalize(command, parsed.params),
            event_source=self,
            extra_args=parsed.extra_args,
            ctx=ctx,
        )
        return self._dispatch_event(event)


    # called via click binder
    def _dispatch(
            self,
            defpath: str,
            kwargs: dict[str, Any],
            extra_args: Sequence[str]|None = None,
            ctx: CliRuntimeContext|None = None,
            ) -> Any:
        logging.debug(f"@@@ Dispatcher._dispatcher called {defpath}")
        command = self.cli_def.find_by_defpath(defpath)
        if command is None:
            raise RuntimeError(f"Command not found from defpath: [{defpath}]")
        assert isinstance(command, (ResolvedCliDef, ResolvedCommandDef))
        params = self._normalize(command, dict(kwargs))
        event = CliEvent.create(
            path=defpath,
            command=command,
            params=params,
            event_source=self,
            extra_args=extra_args,
            ctx=ctx,
        )
        return self._dispatch_event(event)


    def _dispatch_event(self, event: CliEvent) -> CliHandlerResult:
        if self._pre_dispatch_hook is not None:
            try:
                self._pre_dispatch_hook(event)
            except PreDispatchError as exc:
                message = str(exc) or "Pre-dispatch hook rejected the command"
                logging.error("%s: %s", event.command.defpath, message)
                return CliHandlerResult.make_error(event, message)

        if self._dry_run_handler:
            handler = self._dry_run_handler
        else:
            handler = self._resolve_handler(event.command) or self.fallback_handler
        result = handler(event)
        return self.normalize_result(result, event)


    def _build_event(
            self,
            args: argparse.Namespace,
            extra_args: Sequence[str]|None = None,
            ctx: CliRuntimeContext|None = None,
            ):
        command: ResolvedCommandDef|None = getattr(args, "_command", None)
        path = getattr(args, "_path", None)

        if command is None or path is None:
            raise RuntimeError("No command metadata found")

        params = {
            k: v for k, v in vars(args).items()
            if not k.startswith("_") and (
                k not in ("_path", "_command", "command"))
        }
        params = self._normalize(command, params)

        event = CliEvent(
            path=path,
            command=command,
            params=params,
            event_source=self,
            extra_args=list(extra_args) if extra_args else None,
            ctx=ctx,
        )

        return event


    def _normalize(
            self,
            command: ResolvedExecutableNode,
            params: Mapping[str, Any],
            ):
        result = {}

        params = dict(params)

        # apply bound params
        if command.bound_params:
            params.update(command.bound_params)

        # key → ArgumentDef のマップ作る
        arg_map = {arg.key: arg for arg in command.arguments}

        for k, v in params.items():
            arg = arg_map.get(k)

            if arg is None:
                result[k] = v
                continue

            mult: MultDef = arg.mult

            # unbox if mult definition is (1,1)
            if mult.is_fixed and mult.lower == 1:
                if isinstance(v, list) and arg.get_action() != "append":
                    result[k] = v[0] if v else None
                else:
                    result[k] = v
            else:
                result[k] = v

        return result

    def _resolve_handler(self, command: ResolvedExecutableNode):
        path = command.defpath  # "MyCLI/command1"

        handler = get_registered_handler(path)
        if handler:
            logging.debug(f"handler found in registry: {path}")
            return handler

        if command.entrypoint:
            return self._resolve_handler_entrypoint(command.entrypoint)

        logging.debug(f"handler NOT found {path} -> fallback")
        return self.fallback_handler


    def _resolve_handler_entrypoint(self, handler_str: str) -> Callable | None:
        if handler_str is None:
            return None

        # at first find in cache
        if handler_str in self._handler_cache:
            return self._handler_cache[handler_str]

        module_path, func_name = handler_str.split(":")
        try:
            module = importlib.import_module(module_path)
        except ModuleNotFoundError:
            raise RuntimeError(f"Failed to load handler: {handler_str}")

        func = getattr(module, func_name)
        if func is None:
            raise RuntimeError(f"Failed to load handler: {handler_str}")

        self._handler_cache[handler_str] = func
        return func


    def normalize_result(self, result: Any, event: CliEvent) -> CliHandlerResult:
        if result is None:
            return CliHandlerResult(defpath=event.command.defpath)

        if isinstance(result, CliHandlerResult):
            return result

        return CliHandlerResult(
            defpath=event.command.defpath,
            data=result
        )
