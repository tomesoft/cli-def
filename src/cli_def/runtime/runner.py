# cli_def/runtime/runner.py
from __future__ import annotations
from typing import Sequence, Iterable, Any, Callable, TYPE_CHECKING, Tuple

import io
from contextlib import redirect_stdout, redirect_stderr
import sys
import argparse
import logging

from ..core.models import (
    CliDef,
    CommandDef,
    ResolvedCliDef,
    ResolvedCommandDef,
    ResolvedExecutableNode,
)
from ..backend.argparse import ArgparseBuilder
from ..ops import CliDefDumper
from ..ops.utils.pretty_renderer import PrettyRenderer
from ..ops.utils.renderer import Column, Style
from ..ops.utils.renderer_ops import TableBuilder
from ..core.resolver import CliDefResolver
from ..core.models.spec_type import SpecTypeValidationMode
from ..core.parser import ArgumentParseResult, CliArgumentParser, ParamsView


from .dispatcher import CliDispatcher
from .context import CliRuntimeContext
from .event import CliEvent
from .result import (
    CliHandlerResult,
    CliHandlerResultKind,
    CliResult,
)
from .utils import (
    make_runtime_context,
    setup_logging,
)
if TYPE_CHECKING:
    from .session import CliSession

class CliRunner:

    def __init__(
            self,
            cli_def: CliDef,
            fallback_handler: Callable[[CliEvent], CliHandlerResult|None]|None = None,
            *,
            default_backend: str="argparse",
            default_ctx: CliRuntimeContext|None = None,
            session: CliSession|None = None,
            handle_early_parse: bool = False,
            dry_run_handler: Callable[[CliEvent], CliHandlerResult|None]|None = None,
            pre_dispatch_hook: Callable[[CliEvent], None]|None = None,
            spec_type_mode: SpecTypeValidationMode = "permissive",
            ):
        self.cli_def = cli_def
        self.fallback_handler = fallback_handler
        self.default_backend = default_backend
        self.backend: str|None = None
        self.default_ctx = default_ctx
        self.session = session
        self._handle_early_parse: bool = handle_early_parse

        self.cli_def_resolved: ResolvedCliDef = CliDefResolver().resolve(self.cli_def)
        self.ctx: CliRuntimeContext|None = None
        self.builder: ArgparseBuilder = ArgparseBuilder()
        self.dispatcher: CliDispatcher = CliDispatcher(
            self.cli_def_resolved,
            fallback_handler=self.fallback_handler,
            dry_run_handler=dry_run_handler,
            pre_dispatch_hook=pre_dispatch_hook,
            spec_type_mode=spec_type_mode,
        )


    def run(self, argv: Iterable[str]| str | None = None) -> CliResult:
        #print("@@@1")
        argv = self._normalize_argv(argv)
        #print("@@@2")

        if self._handle_early_parse:
            early = self._early_parse(argv)
            if not early.ok:
                for error in early.errors:
                    print(f"{self.cli_def.key}: error: {error.message}", file=sys.stderr)
                raise SystemExit(2)
            remaining = early.extra_args
            logging.debug(f"@@@@ early_args:{early.params}, remaining:{remaining}")
            self.ctx = self._make_context(early.params)
            self.ctx.help_requested = early.help_requested
        else:
            remaining = argv
            self.ctx = self._make_context()

        #print("@@@3")
        # if self._should_show_help(argv):
        #     self._show_help()
        #     return CliResult([], exit_code=1)

        #print("@@@4")
        self._setup_runtime()

        #print("@@@5")
        self.backend = self._determine_backend()

        #print("@@@6")
        handler_result = self._execute_backend(remaining)
        #print(f"@@@ hander_result type = {type(handler_result)}")
        #print("@@@7")
        if isinstance(handler_result, int):
            return CliResult([], exit_code=handler_result)
        if self.session:
            self.session.result_store.add(handler_result)
        #print("@@@8")
        return self._normalize_result([handler_result])


    def run_and_capture(self, argv: Iterable[str] | str | None = None) -> Tuple[CliResult, str, str]:
        out = io.StringIO()
        err = io.StringIO()

        try:
            with redirect_stdout(out), redirect_stderr(err):
                result = self.run(argv)
        except Exception as e:
            return CliResult([], exit_code=1), out.getvalue(), err.getvalue()

        return result, out.getvalue(), err.getvalue()


    def compute_exit_code(self, results: Iterable[CliHandlerResult]):
        results = list(results)
        if len(results) == 1 and isinstance(results[0], int):
            # click returns 2 when parser error happened
            return results[0]
        for r in results:
            if r.kind == CliHandlerResultKind.FAILED:
                return 1
        return 0

    def _normalize_argv(self, argv: Iterable[str]|None) -> list[str]:
        if argv is None:
            argv = sys.argv[1:]

        if isinstance(argv, str):
            import shlex
            argv = shlex.split(argv)

        return list(argv)


    def _early_parse(self, argv: Sequence[str]) -> ArgumentParseResult:
        early_node = self._get_early_command()
        return CliArgumentParser().parse_early(early_node.arguments, argv)


    def _get_early_command(self) -> CommandDef:
        early_node = self.cli_def.select_first(lambda n: n.key == CommandDef.EARLY)
        if not isinstance(early_node, CommandDef):
            raise RuntimeError("No _early command definition found")
        return early_node


    def _make_context(self, args: ParamsView|None=None):
        return make_runtime_context(args, self.default_ctx)


    def _setup_runtime(self):
        assert self.ctx is not None
        setup_logging(self.ctx)


    def _should_show_help(self, argv: Sequence[str]):
        return "--help" in argv or "-h" in argv


    def show_help(self, use_backend: bool = False):
        return self._show_help()


    def show_repl_help(self, command_path: Sequence[str] = ()) -> bool:
        if not command_path:
            self._show_command_summary()
            return True

        command = self._find_public_command(command_path)
        if command is None:
            print(f"Unknown command: {' '.join(command_path)}")
            return False

        self.builder.build(self.cli_def_resolved)
        parser = self.builder.defpath_mapping.get(command.defpath)
        assert isinstance(parser, argparse.ArgumentParser)
        parser.print_help()
        return True


    def _show_command_summary(
            self, commands: Sequence[ResolvedCommandDef]|None = None):
        public_commands = [
            command
            for command in (
                self.cli_def_resolved.commands if commands is None else commands
            )
            if command.visibility == "public"
        ]
        self._show_summary(
            "Commands:", "command",
            [(command.key, command.help or "") for command in public_commands],
        )


    def _show_early_options(self):
        options = [
            argument for argument in self._get_early_command().arguments
            if argument.option is not None
        ]
        if not options:
            return

        rows = []
        for argument in options:
            assert argument.option is not None
            label = ", ".join([argument.option, *argument.aliases])
            if not argument.is_flag and argument.mult.upper != 0:
                value = f"<{argument.key}>"
                if argument.mult.upper is None or argument.mult.upper > 1:
                    value += " ..."
                if argument.mult.lower == 0 and (
                    argument.choices is None
                    or argument.mult.upper != 1
                    or None in argument.choices
                ):
                    value = f"[{value}]"
                label += f" {value}"
            description = argument.help or ""
            if argument.choices is not None:
                choices = ", ".join(str(choice) for choice in argument.choices)
                description += f"{' ' if description else ''}(choices: {choices})"
            rows.append((label, description))

        print()
        self._show_summary("Early options:", "option", rows)


    def _show_summary(self, title: str, column: str, rows: list[tuple[str, str]]):
        renderer = PrettyRenderer()
        print(renderer.render_text(title, Style(bold=True, fg_color="cyan")))
        if rows:
            table = TableBuilder.from_columns_and_values(
                [
                    Column(
                        column,
                        default_style=Style(bold=True, fg_color="magenta"),
                    ),
                    Column(
                        "help",
                        default_style=Style(min_width=10),
                    ),
                ],
                rows,
                header_compositions=[],
            )
            for line in renderer.render_table(table):
                print(f"  {line}")


    def _find_public_command(self, command_path: Sequence[str]):
        commands = self.cli_def_resolved.commands
        matched = None
        for key in command_path:
            matched = next(
                (
                    command
                    for command in commands
                    if command.visibility == "public"
                    and (command.key == key or key in command.aliases)
                ),
                None,
            )
            if matched is None:
                return None
            commands = matched.subcommands
        return matched


    def _show_help(self):
        CliDefDumper.dump_pretty(self.cli_def_resolved, as_help=True, as_resolved=True)


    def _show_native_help(self, command: ResolvedExecutableNode):
        if isinstance(command, ResolvedCliDef):
            subcommands = command.commands
        elif isinstance(command, ResolvedCommandDef):
            subcommands = command.subcommands
        else:
            raise TypeError(f"Unsupported help target: {type(command).__name__}")

        if subcommands:
            self._show_command_summary(subcommands)
        else:
            print(CliDefDumper.format_usage(command, color=True))
            print()
            CliDefDumper.dump_pretty(
                command, as_help=True, as_resolved=True, include_hidden=True,
            )
        if command is self.cli_def_resolved and self._handle_early_parse:
            self._show_early_options()


    def _determine_backend(self) -> str:
        assert self.ctx is not None
        backend = self.ctx.backend or self.default_backend
        return backend or "argparse"


    def _execute_backend(self, argv: Sequence[str]) -> Any:
        if self.backend == "native":
            logging.info(f"[native] backend argv:{argv!r}")
            return self._execute_native(argv)
        if self.backend == "click":
            logging.info(f"[click] backend argv:{argv!r}")
            return self._execute_click(argv)

        logging.info(f"[argparse] backend argv:{argv!r}")
        return self._execute_argparse(argv)

    def _execute_native(self, argv: Sequence[str]) -> Any:
        parsed = CliArgumentParser().parse(self.cli_def_resolved, argv)
        if parsed.help_requested:
            if parsed.command is None:
                raise RuntimeError("Native parser returned help without a command")
            self._show_native_help(parsed.command)
            return 0
        if not parsed.ok:
            for error in parsed.errors:
                print(f"error: {error.message}", file=sys.stderr)
            return 2
        return self.dispatcher.dispatch_parsed(parsed, ctx=self.ctx)


    def _execute_argparse(self, argv: Sequence[str]) -> Any:
        builder = self.builder
        if builder is None:
            builder = ArgparseBuilder()
        parser = builder.build(self.cli_def_resolved)
        args, remaining = parser.parse_known_args(args=argv)
        return self.dispatcher.dispatch(args, remaining, ctx=self.ctx)


    def _execute_click(self, argv: Sequence[str]) -> Any:
        import click
        from ..backend.click import ClickBuilder, ClickBinder
        builder = ClickBuilder()
        root = builder.build(self.cli_def_resolved)

        binder = ClickBinder(dispatcher=self.dispatcher, ctx=self.ctx)
        binder.bind(builder.defpath_mapping)

        try:
            args=list(argv) if argv is not None else None
            #print(f"@@@ argv = {args!r}")
            result = root(
                args=args,
                standalone_mode=False,
            )

            return result

        except click.exceptions.NoArgsIsHelpError as e:
            click.echo(e.ctx.get_help())
            return 0

        except click.exceptions.ClickException as e:
            e.show()
            #print(f"@@@ click.exception {e.exit_code}")
            return e.exit_code

    def _normalize_result(self, results: Iterable[CliHandlerResult]) -> CliResult:
        exit_code = self.compute_exit_code(results)
        result = CliResult(
            exit_code=exit_code,
            results=list(results) if exit_code < 2 else []
        )
        return result
