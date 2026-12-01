from __future__ import annotations

from dataclasses import dataclass
import json
import re
import shlex
from typing import Sequence

from ...core.parser import CliDefParser
from ...runtime import CliEvent, CliHandlerResult, cli_def_handler


_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")
_INTEGER = re.compile(r"^[+-]?\d+$")
_PLACEHOLDER = re.compile(
    r"^(?P<name>[A-Z][A-Z0-9_]*)(?P<suffix>\?|\*|\+|\.\.\.)?$"
)


@dataclass
class _SketchArgument:
    key: str
    option: str | None = None
    is_flag: bool = False
    type_name: str = "str"
    occurrences: int = 1
    choices: list[str | int] | None = None
    mult: str = "1"


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _table_key(value: str) -> str:
    return value if _BARE_KEY.fullmatch(value) else _quote(value)


def _option_key(option: str) -> str:
    key = option.lstrip("-").replace("-", "_")
    key = re.sub(r"[^A-Za-z0-9_]", "_", key).strip("_")
    return key or "option"


def _is_option(token: str) -> bool:
    if not token.startswith("-") or token == "-":
        return False
    return not _INTEGER.fullmatch(token)


def _infer_type(value: str) -> str:
    return "int" if _INTEGER.fullmatch(value) else "str"


def _infer_choices(value: str) -> list[str | int] | None:
    if len(value) < 3 or not (value.startswith("{") and value.endswith("}")):
        return None

    items = [item.strip() for item in value[1:-1].split(",")]
    if not items or any(not item for item in items):
        return None
    if len(set(items)) != len(items):
        return None

    if all(_INTEGER.fullmatch(item) for item in items):
        return [int(item) for item in items]
    string_items: list[str | int] = list(items)
    return string_items


def _apply_value(argument: _SketchArgument, value: str) -> None:
    argument.is_flag = False
    placeholder = _parse_placeholder(value)
    if placeholder is not None:
        argument.mult = placeholder[1] or argument.mult
        return

    choices = _infer_choices(value)
    if choices is not None:
        argument.choices = choices
        argument.type_name = "int" if all(isinstance(item, int) for item in choices) else "str"
    else:
        argument.type_name = _infer_type(value)


def _parse_placeholder(value: str) -> tuple[str, str | None] | None:
    match = _PLACEHOLDER.fullmatch(value)
    if match is None:
        return None
    suffix = match.group("suffix")
    mult = "+" if suffix == "..." else suffix
    return match.group("name").lower(), mult


def _unique_key(key: str, used: set[str]) -> str:
    if key not in used:
        return key
    suffix = 2
    while f"{key}_{suffix}" in used:
        suffix += 1
    return f"{key}_{suffix}"


def _parse_optional_tokens(
        tokens: Sequence[str],
        ) -> list[tuple[str, tuple[int, ...]]]:
    parsed: list[tuple[str, tuple[int, ...]]] = []
    optional_groups: list[int] = []
    next_group = 1

    for token in tokens:
        while token.startswith("["):
            optional_groups.append(next_group)
            next_group += 1
            token = token[1:]

        trailing = 0
        while token.endswith("]"):
            trailing += 1
            token = token[:-1]
        if trailing > len(optional_groups):
            raise ValueError("unexpected ']' in command line")

        if token:
            parsed.append((token, tuple(optional_groups)))
        for _ in range(trailing):
            optional_groups.pop()

    if optional_groups:
        raise ValueError("unclosed '[' in command line")
    return parsed


def _parse_arguments(
        tokens: Sequence[tuple[str, tuple[int, ...]]],
        ) -> list[_SketchArgument]:
    arguments: list[_SketchArgument] = []
    options: dict[str, _SketchArgument] = {}
    used_keys: set[str] = set()
    positional_count = 0
    force_positional = False
    index = 0

    while index < len(tokens):
        token, optional_groups = tokens[index]
        is_optional = bool(optional_groups)
        if token == "--" and not force_positional:
            force_positional = True
            index += 1
            continue

        if not force_positional and _is_option(token):
            option, separator, inline_value = token.partition("=")
            existing = options.get(option)
            if existing is not None:
                existing.occurrences += 1
                value: str | None = inline_value if separator else None
                if not separator and index + 1 < len(tokens):
                    next_token, next_optional_groups = tokens[index + 1]
                    if (
                        not _is_option(next_token)
                        and next_optional_groups == optional_groups
                    ):
                        value = next_token
                        index += 1
                if value is not None:
                    _apply_value(existing, value)
                if is_optional and existing.mult == "1":
                    existing.mult = "?"
                index += 1
                continue

            value: str | None = inline_value if separator else None
            if not separator and index + 1 < len(tokens):
                next_token, next_optional_groups = tokens[index + 1]
                if (
                    not _is_option(next_token)
                    and next_optional_groups == optional_groups
                ):
                    value = next_token
                    index += 1

            key = _unique_key(_option_key(option), used_keys)
            used_keys.add(key)
            argument = _SketchArgument(
                key=key,
                option=option,
                is_flag=value is None,
                type_name=_infer_type(value) if value is not None else "str",
            )
            if value is not None:
                _apply_value(argument, value)
            if is_optional and argument.mult == "1":
                argument.mult = "?"
            arguments.append(argument)
            options[option] = argument
        else:
            positional_count += 1
            placeholder = _parse_placeholder(token)
            inferred_key = placeholder[0] if placeholder is not None else f"arg{positional_count}"
            key = _unique_key(inferred_key, used_keys)
            used_keys.add(key)
            argument = _SketchArgument(
                key=key,
                type_name=_infer_type(token),
                mult="?" if is_optional else "1",
            )
            _apply_value(argument, token)
            if is_optional and argument.mult == "1":
                argument.mult = "?"
            arguments.append(argument)

        index += 1

    return arguments


def _render_argument(argument: _SketchArgument) -> str:
    mult = (
        f"mult={_quote(argument.mult)}"
        if argument.mult != "1"
        else "mult=1"
    )
    fields = [f"key={_quote(argument.key)}"]
    if argument.option is not None:
        fields.append(f"option={_quote(argument.option)}")
        if argument.is_flag:
            fields.extend(["is_flag=true", "default=false"])
        else:
            fields.append(mult)
            fields.append(f"type={_quote(argument.type_name)}")
            if argument.choices is not None:
                fields.append(f"choices={json.dumps(argument.choices)}")
            if argument.occurrences > 1 and argument.mult == "1":
                fields.append('action="append"')
    else:
        fields.extend([mult, f"type={_quote(argument.type_name)}"])
        if argument.choices is not None:
            fields.append(f"choices={json.dumps(argument.choices)}")
    return "  {" + ", ".join(fields) + "}"


def render_sketch(command_line: str | Sequence[str]) -> str:
    if isinstance(command_line, str):
        tokens = shlex.split(command_line)
    else:
        tokens = list(command_line)
        if len(tokens) == 1:
            tokens = shlex.split(tokens[0])

    if tokens[:1] == ["--"]:
        tokens = tokens[1:]
    if not tokens:
        raise ValueError("a command line is required")

    cli_name = tokens.pop(0)
    if _is_option(cli_name):
        raise ValueError("the command line must start with an executable name")

    command_name: str | None = None
    if (
        tokens
        and not _is_option(tokens[0])
        and _parse_placeholder(tokens[0].lstrip("[").rstrip("]")) is None
    ):
        command_name = tokens.pop(0)

    marked_tokens = _parse_optional_tokens(tokens)
    arguments = _parse_arguments(marked_tokens)
    lines = [
        "# Generated by cli-def sketch; review inferred keys and types.",
        "[cli]",
        f"key = {_quote(cli_name)}",
    ]

    if command_name is not None:
        lines.extend([
            "",
            f"[cli.{_table_key(command_name)}]",
        ])

    if arguments:
        lines.extend([
            "args = [",
            ",\n".join(_render_argument(arg) for arg in arguments),
            "]",
        ])

    return "\n".join(lines) + "\n"


def sketch_interactively() -> list[str]:
    snippets: list[str] = []
    parser = CliDefParser()

    while True:
        try:
            command_line = input("sketch> ")
        except EOFError:
            print()
            break

        command_line = command_line.strip()
        if command_line.lower() in {"exit", "quit", ":exit", ":quit"}:
            break
        if not command_line:
            continue

        try:
            snippet = render_sketch(command_line)
            parser.parse_from_toml_text(snippet)
        except (ValueError, SyntaxError) as exc:
            print(f"[Error] {exc}")
            continue

        print(snippet, end="")
        snippets.append(snippet)

    return snippets


@cli_def_handler(
    "/cli-def/sketch",
    description="builtin sketch command handler",
    late_binding=True,
)
def run_sketch(event: CliEvent) -> CliHandlerResult:
    if event.params.get("interactive", False):
        snippets = sketch_interactively()
        return CliHandlerResult.make_result(event, "run_sketch", data=snippets)

    try:
        snippet = render_sketch(event.extra_args or [])
    except ValueError as exc:
        message = str(exc)
        print(f"Error: {message}")
        return CliHandlerResult.make_error(event, message)

    print(snippet, end="")
    return CliHandlerResult.make_result(event, "run_sketch", data=snippet)
