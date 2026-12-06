from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from ..models import (
    ArgumentDef,
    ResolvedArgumentDef,
    ResolvedCliDef,
    ResolvedCommandDef,
    ResolvedExecutableNode,
)
from ..models.spec_type import IntegerChoices
from .params import ParamsView

ParserArgument = ArgumentDef | ResolvedArgumentDef


@dataclass(frozen=True)
class ArgumentParseError:
    code: str
    message: str
    token: str | None = None


@dataclass
class ArgumentParseResult:
    command: ResolvedExecutableNode | None = None
    params: ParamsView = field(default_factory=ParamsView)
    extra_args: list[str] = field(default_factory=list)
    errors: list[ArgumentParseError] = field(default_factory=list)
    help_requested: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors


class CliArgumentParser:
    """Backend-independent parser for a resolved CLI definition."""

    def parse(
        self,
        cli_def: ResolvedCliDef,
        argv: Sequence[str],
    ) -> ArgumentParseResult:
        return self._parse_node(cli_def, list(argv), {}, [])

    def parse_early(
        self,
        arguments: Sequence[ArgumentDef],
        argv: Sequence[str],
    ) -> ArgumentParseResult:
        """Parse early arguments while retaining tokens needed by the next parser."""
        tokens = list(argv)
        defaults = self._defaults(arguments)
        params = {
            argument.get_dest() or argument.key: defaults[argument.key]
            for argument in arguments
        }
        options = self._option_map(arguments)
        positionals = [argument for argument in arguments if argument.is_positional]
        positional_index = 0
        remaining: list[str] = []
        errors: list[ArgumentParseError] = []
        help_requested = False
        index = 0

        for argument in arguments:
            action = argument.get_action()
            supported = (
                (None, "store_true", "store_false") if argument.is_flag
                else (None, "store", "append")
            )
            if action not in supported:
                errors.append(ArgumentParseError(
                    "E_UNSUPPORTED_ACTION",
                    f"Unsupported early argument action {action!r} for {argument.key!r}",
                ))
        if errors:
            return ArgumentParseResult(params=ParamsView(params), errors=errors)

        while index < len(tokens):
            token = tokens[index]
            if token == "--":
                remaining.extend(tokens[index:])
                break

            name, inline_value = self._split_option(token)
            argument = options.get(name)
            if argument is not None:
                if argument.is_flag and inline_value is not None:
                    errors.append(ArgumentParseError(
                        "E_OPTION_VALUE_UNEXPECTED",
                        f"Option {name!r} does not take a value",
                        token,
                    ))
                    break
                index, value, error = self._parse_option_value(
                    argument, tokens, index, inline_value
                )
                if error is None:
                    error = self._validate_choices(argument, value)
                if error is not None:
                    errors.append(error)
                    break
                self._store_option(
                    params, argument, value, key=argument.get_dest() or argument.key
                )
                continue

            if token in ("-h", "--help"):
                help_requested = True
                remaining.append(token)
                index += 1
                continue

            if token.startswith("-"):
                remaining.append(token)
                index += 1
                continue

            if positional_index < len(positionals):
                argument = positionals[positional_index]
                count, value, error = self._parse_positional_value(
                    argument, tokens[index:], command_token_names=set()
                )
                if error is not None:
                    errors.append(error)
                    break
                value = self._normalize_value(argument, value)
                error = self._validate_choices(argument, value)
                if error is not None:
                    errors.append(error)
                    break
                self._store_option(params, argument, value)
                positional_index += 1
                index += count
                continue

            remaining.append(token)
            index += 1

        if not errors:
            errors.extend(self._validate_required_positionals(positionals, params))
        return ArgumentParseResult(
            params=ParamsView(params),
            extra_args=remaining,
            errors=errors,
            help_requested=help_requested,
        )

    def _parse_node(
        self,
        command: ResolvedExecutableNode,
        argv: list[str],
        inherited_params: dict[str, Any],
        inherited_extra_args: list[str],
    ) -> ArgumentParseResult:
        params = dict(inherited_params)
        params.update(self._defaults(command.arguments))
        extra_args = list(inherited_extra_args)
        errors: list[ArgumentParseError] = []
        positionals = [
            arg for arg in command.arguments
            if arg.is_positional and not arg.has_bound_value
        ]
        positional_index = 0
        option_map = self._option_map(command.arguments)
        commands = (
            list(command.commands)
            if isinstance(command, ResolvedCliDef)
            else list(command.subcommands)
            if isinstance(command, ResolvedCommandDef)
            else []
        )
        index = 0

        while index < len(argv):
            token = argv[index]

            if token == "--":
                extra_args.extend(argv[index + 1:])
                break

            if token in ("-h", "--help") and self.help_enabled(command):
                return ArgumentParseResult(
                    command=command,
                    params=ParamsView(params),
                    extra_args=extra_args,
                    errors=errors,
                    help_requested=True,
                )

            option_match = self._split_option(token)
            argument = option_map.get(option_match[0])
            if argument is not None:
                inline_value = option_match[1]
                next_index, value, error = self._parse_option_value(
                    argument, argv, index, inline_value
                )
                if error is not None:
                    errors.append(error)
                    break
                error = self._validate_choices(argument, value)
                if error is not None:
                    errors.append(error)
                    break
                self._store_option(params, argument, value)
                index = next_index
                continue

            matched_command = self._find_command(commands, token)
            if matched_command is not None:
                missing_errors = self._validate_required_positionals(
                    positionals, params
                )
                errors.extend(missing_errors)
                if errors:
                    return ArgumentParseResult(
                        command=matched_command,
                        params=ParamsView(params),
                        extra_args=extra_args,
                        errors=errors,
                    )
                return self._parse_node(
                    matched_command,
                    argv[index + 1:],
                    params,
                    extra_args,
                )

            if positionals and positional_index < len(positionals):
                argument = positionals[positional_index]
                count, value, error = self._parse_positional_value(
                    argument,
                    argv[index:],
                    command_token_names=self._command_names(commands),
                )
                if error is not None:
                    errors.append(error)
                    break
                value = self._normalize_value(argument, value)
                error = self._validate_choices(argument, value)
                if error is not None:
                    errors.append(error)
                    break
                params[argument.key] = value
                positional_index += 1
                index += count
                continue

            if token.startswith("-"):
                extra_args.append(token)
                index += 1
                continue

            if commands:
                errors.append(
                    ArgumentParseError(
                        "E_UNKNOWN_COMMAND",
                        f"Unknown command: {token!r}",
                        token,
                    )
                )
                break

            extra_args.append(token)
            index += 1

        errors.extend(self._validate_required_positionals(positionals, params))
        return ArgumentParseResult(
            command=command,
            params=ParamsView(params),
            extra_args=extra_args,
            errors=errors,
        )

    def _defaults(
        self,
        arguments: Sequence[ParserArgument],
    ) -> dict[str, Any]:
        result = {}
        for argument in arguments:
            if isinstance(argument, ResolvedArgumentDef) and argument.has_bound_value:
                result[argument.key] = argument.bound_value
            elif argument.is_flag:
                result[argument.key] = argument.get_action() == "store_false"
            else:
                result[argument.key] = argument.default
        return result

    def _option_map(
        self,
        arguments: Sequence[ParserArgument],
    ) -> dict[str, ParserArgument]:
        result = {}
        for argument in arguments:
            if argument.option and not (
                isinstance(argument, ResolvedArgumentDef) and argument.has_bound_value
            ):
                result[argument.option] = argument
                for alias in argument.aliases:
                    result[alias] = argument
        return result

    def _split_option(self, token: str) -> tuple[str, str | None]:
        if token.startswith("--") and "=" in token:
            option, value = token.split("=", 1)
            return option, value
        return token, None

    def _parse_option_value(
        self,
        argument: ParserArgument,
        argv: list[str],
        index: int,
        inline_value: str | None,
    ) -> tuple[int, Any, ArgumentParseError | None]:
        action = argument.get_action()
        if argument.is_flag:
            value = action != "store_false"
            return index + 1, value, None

        if inline_value is not None:
            values = [inline_value]
            if argument.mult.upper != 1:
                return (
                    index + 1,
                    None,
                    ArgumentParseError(
                        "E_INLINE_VALUE_UNSUPPORTED",
                        f"Option {argument.option!r} expects "
                        f"{argument.mult.lower}..{argument.mult.upper!s} values",
                        argument.option,
                    ),
                )
        else:
            count, values = self._consume_values(
                argument, argv[index + 1:]
            )
            next_index = index + 1 + count
            if len(values) < argument.mult.lower:
                return (
                    next_index,
                    None,
                    ArgumentParseError(
                        "E_OPTION_VALUE_MISSING",
                        f"Option {argument.option!r} requires "
                        f"{argument.mult.lower} value(s)",
                        argument.option,
                    ),
                )
            return next_index, self._normalize_value(argument, values), None

        if len(values) < argument.mult.lower:
            return (
                index + 1,
                None,
                ArgumentParseError(
                    "E_OPTION_VALUE_MISSING",
                    f"Option {argument.option!r} requires "
                    f"{argument.mult.lower} value(s)",
                    argument.option,
                ),
            )
        return index + 1, self._normalize_value(argument, values), None

    def _parse_positional_value(
        self,
        argument: ParserArgument,
        argv: list[str],
        *,
        command_token_names: set[str],
    ) -> tuple[int, Any, ArgumentParseError | None]:
        stop_at = next(
            (
                index
                for index, token in enumerate(argv)
                if token in command_token_names or token.startswith("-")
            ),
            len(argv),
        )
        candidates = argv[:stop_at]
        maximum = argument.mult.upper
        count = min(len(candidates), maximum) if maximum is not None else len(candidates)
        if count < argument.mult.lower:
            return (
                0,
                None,
                ArgumentParseError(
                    "E_POSITIONAL_VALUE_MISSING",
                    f"Argument {argument.key!r} requires "
                    f"{argument.mult.lower} value(s)",
                ),
            )
        return count, candidates[:count], None

    def _consume_values(
        self,
        argument: ParserArgument,
        argv: list[str],
    ) -> tuple[int, list[str]]:
        maximum = argument.mult.upper
        values = []
        for token in argv:
            if token.startswith("-"):
                break
            if maximum is not None and len(values) >= maximum:
                break
            values.append(token)

        return len(values), values

    def _store_option(
        self,
        params: dict[str, Any],
        argument: ParserArgument,
        value: Any,
        *,
        key: str | None = None,
    ) -> None:
        key = key or argument.key
        if argument.get_action() == "append":
            existing = params.get(key)
            if not existing:
                existing = []
            elif isinstance(existing, list):
                existing = list(existing)
            else:
                existing = [existing]
            existing.append(value)
            params[key] = existing
        else:
            params[key] = value

    def _normalize_value(
        self,
        argument: ParserArgument,
        values: Any,
    ) -> Any:
        if not isinstance(values, (list, tuple)):
            return values
        if not values and argument.mult.is_optional:
            return None
        if argument.mult.upper == 1:
            return values[0]
        return values

    def _validate_required_positionals(
        self,
        arguments: Sequence[ParserArgument],
        params: dict[str, Any],
    ) -> list[ArgumentParseError]:
        errors = []
        for argument in arguments:
            value = params.get(argument.key)
            present = value is not None and value != [] and value != ()
            if argument.mult.lower > 0 and not present:
                errors.append(
                    ArgumentParseError(
                        "E_POSITIONAL_REQUIRED",
                        f"Missing required argument: {argument.key}",
                    )
                )
        return errors

    def _validate_choices(
        self,
        argument: ParserArgument,
        value: Any,
    ) -> ArgumentParseError | None:
        if argument.choices is None:
            return None
        choices = (
            IntegerChoices(argument.choices)
            if argument.spec_type is not None
            and argument.spec_type.base_type == "num"
            else argument.choices
        )
        values = value if isinstance(value, (list, tuple)) else (value,)
        for item in values:
            if item not in choices:
                return ArgumentParseError(
                    "E_INVALID_CHOICE",
                    f"Invalid choice {item!r} for {argument.key!r}; "
                    f"expected one of {list(argument.choices)!r}",
                    str(item),
                )
        return None

    def _find_command(
        self,
        commands: Sequence[ResolvedCommandDef],
        token: str,
    ) -> ResolvedCommandDef | None:
        return next(
            (
                command
                for command in commands
                if command.key == token or token in command.aliases
            ),
            None,
        )

    def _command_names(
        self,
        commands: Sequence[ResolvedCommandDef],
    ) -> set[str]:
        return {
            name
            for command in commands
            for name in (command.key, *command.aliases)
        }

    @staticmethod
    def help_enabled(command: ResolvedExecutableNode) -> bool:
        return bool(command.extra_defs.get(
            "add_help", command.definition.extra_defs.get("add_help", True)
        ))
