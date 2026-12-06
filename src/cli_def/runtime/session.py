# cli_def/runtime/session.py
from __future__ import annotations
from typing import (
    Optional,
    Callable,
    Any,
    Protocol,
    TYPE_CHECKING,
    Iterable,
    Mapping,
)
from dataclasses import dataclass

import logging
import os
import pprint
import re
import json
import shlex
import io
import sys
import ast
import keyword
import tokenize
from pathlib import Path
try:
    import readline
except ImportError:
    pass

try:
    from prompt_toolkit import PromptSession as _PromptSession
    from prompt_toolkit.completion import (
        Completion as _Completion,
        PathCompleter as _PathCompleter,
    )
    from prompt_toolkit.formatted_text import ANSI as _ANSI
    from prompt_toolkit.shortcuts import CompleteStyle as _CompleteStyle
    PROMPT_TOOLKIT_AVAILABLE = True
except ImportError:
    PROMPT_TOOLKIT_AVAILABLE = False
    _PromptSession = None
    _Completion = None
    _PathCompleter = None
    _ANSI = None
    _CompleteStyle = None

if TYPE_CHECKING:
    from prompt_toolkit.completion import Completer as CliReplCompleterBase
else:
    try:
        from prompt_toolkit.completion import Completer as CliReplCompleterBase
    except ImportError:
        class CliReplCompleterBase:
            pass

from ..core.models.raw import CliDef
from ..core.parser import CliDefParser
from ..core.models.spec_type import SpecTypeValidationMode
from ..ops.utils.pretty_renderer import PrettyRenderer
from ..ops.utils.renderer import Style
from .runner import CliRunner
from .context import CliRuntimeContext
from .result import ResultStore, ResultView, CliHandlerResult
from .event import CliEvent


# --------------------------------------------------------------------------------
# CliSession protocol
# --------------------------------------------------------------------------------
class CliSessionProtocol(Protocol):
    def repl(self):
        ...

    def push_repl_mode(self, name: str, mode_handler: Callable[[CliSessionProtocol, str], bool], prompt: str):
        ...

    def pop_repl_mode(self) -> bool:
        ...

    @property
    def result_store(self) -> ResultStore:
        ...


# --------------------------------------------------------------------------------
# Misc dataclasses
# --------------------------------------------------------------------------------
@dataclass
class ReplModeRecord:
    name: str
    mode_handler: Callable[[CliSession, str], bool]
    prompt: str|None


@dataclass(frozen=True)
class SpecTypeCompletionContext:
    spec_type: Any
    argument: Any
    executable: Any
    prefix: str
    completed_tokens: list[str]


SpecTypeCompletion = str | tuple[str, str]
SpecTypeCompleter = Callable[
    [SpecTypeCompletionContext],
    Iterable[SpecTypeCompletion],
]


class CliReplCompleter(CliReplCompleterBase):
    BUILTIN_COMMANDS = (
        (":help", "Show command help"),
        (":reload", "Reload the current CLI definition"),
        (":load", "Load a CLI definition file"),
        (":save", "Save the REPL journal"),
        (":eval", "Enter expression evaluation mode"),
        (":exit", "Exit the REPL"),
        (":quit", "Exit the REPL"),
    )

    def __init__(self, session: CliSession):
        self.session = session

    def get_completions(self, document: Any, complete_event: Any):
        if _Completion is None:
            return
        if self.session._mode_stack:
            mode = self.session._mode_stack[-1]
            if mode.name == "eval":
                yield from self.session._eval_completions(document.text_before_cursor)
            return

        text = document.text_before_cursor
        tokens = text.split()
        if text and not text[-1].isspace():
            word_before_cursor = tokens[-1]
            completed_tokens = tokens[:-1]
        else:
            word_before_cursor = ""
            completed_tokens = tokens

        executable, remaining_tokens = self.session._resolve_completion_command(
            completed_tokens
        )
        value_argument, value_prefix = self.session._value_argument(
            executable,
            remaining_tokens,
            word_before_cursor,
        )
        if value_argument is not None and value_argument.spec_type is not None:
            provider = self.session.spec_type_completers.get(
                value_argument.spec_type.key
            )
            if provider is not None:
                context = SpecTypeCompletionContext(
                    spec_type=value_argument.spec_type,
                    argument=value_argument,
                    executable=executable,
                    prefix=value_prefix,
                    completed_tokens=remaining_tokens,
                )
                for candidate in provider(context):
                    if isinstance(candidate, str):
                        candidate_text = candidate
                        description = value_argument.help or "value"
                    elif (
                        isinstance(candidate, tuple)
                        and len(candidate) == 2
                        and isinstance(candidate[0], str)
                        and isinstance(candidate[1], str)
                    ):
                        candidate_text, description = candidate
                    else:
                        raise TypeError(
                            "spec type completer must yield str or tuple[str, str]"
                        )
                    if candidate_text.startswith(value_prefix):
                        yield _Completion(
                            candidate_text[len(value_prefix):],
                            start_position=0,
                            display=candidate_text,
                            display_meta=description,
                        )
                return

        value_argument, path_prefix = self.session._path_value_argument(
            executable,
            remaining_tokens,
            word_before_cursor,
        )
        if value_argument is not None and _PathCompleter is not None:
            spec_type = value_argument.spec_type
            assert spec_type is not None
            kind = spec_type.kind
            suffixes = tuple(spec_type.suffixes or ())
            path_completer = _PathCompleter(
                only_directories=kind == "directory",
                file_filter=(
                    (
                        lambda path: (
                            os.path.isdir(path)
                            or (
                                os.path.isfile(path)
                                and (not suffixes or path.endswith(suffixes))
                            )
                        )
                    )
                    if kind == "file"
                    else None
                ),
                expanduser=True,
            )
            path_document_type = type(document)
            path_document = path_document_type(path_prefix)
            for completion in path_completer.get_completions(
                path_document,
                complete_event,
            ):
                yield completion
            return

        for text_value, meta in self.session._completion_candidates(
            completed_tokens
        ):
            if text_value.startswith(word_before_cursor):
                yield _Completion(
                    text_value,
                    start_position=-len(word_before_cursor),
                    display_meta=meta,
                )


# --------------------------------------------------------------------------------
# CliSession class
# --------------------------------------------------------------------------------
class CliSession(CliSessionProtocol):
    _DEFAULT_PROMPT="cli-def> "
    _DEFAULT_JOURNAL_PATH = "repl-journal.jsonl"

    SAFE_BUILTINS = {
        "len": len,
        "sorted": sorted,
        "min": min,
        "max": max,
        "sum": sum,
        "list": list,
        "set": set,
        "tuple": tuple,
        "dict": dict,
        "str": str,
        "repr": repr,
        "bool": bool,
        "int": int,
        "float": float,
        "enumerate": enumerate,
        "zip": zip,
        "range": range,
        "any": any,
        "all": all,
    }

    SAFE_GLOBALS = {
        "__builtins__": SAFE_BUILTINS
    }


    def __init__(
            self,
            cli_def: CliDef,
            fallback_handler: Callable[[CliEvent], CliHandlerResult|None]|None = None,
            profile: str|None = None,
            cli_def_file: str|None = None,
            *,
            ctx: CliRuntimeContext|None = None,
            pre_dispatch_hook: Callable[[CliEvent], None]|None = None,
            spec_type_mode: SpecTypeValidationMode = "permissive",
            spec_type_completers: Mapping[str, SpecTypeCompleter]|None = None,
            ):
        self.cli_def: CliDef = cli_def
        self.fallback_handler: Callable[[CliEvent], CliHandlerResult|None]|None = fallback_handler
        self.profile = profile
        self._cli_def_file = cli_def_file
        self.runtime_ctx = ctx
        self.pre_dispatch_hook = pre_dispatch_hook
        self.spec_type_mode: SpecTypeValidationMode = spec_type_mode
        self._spec_type_completers: dict[str, SpecTypeCompleter] = dict(
            spec_type_completers or {}
        )

        self._result_store = ResultStore()

        self._mode_stack: list[ReplModeRecord] = []
        self._prompt_renderer = PrettyRenderer()
        self._prompt_session = None

        self._build_runtime()

    # --- lifecycle -------------------------------------------------

    def _build_runtime(self):
        self.runner = CliRunner(
            self.cli_def,
            fallback_handler=self.fallback_handler,
            default_ctx=self.runtime_ctx,
            session=self,
            pre_dispatch_hook=self.pre_dispatch_hook,
            spec_type_mode=self.spec_type_mode,
        )

    def _make_prog_name(self) -> str:
        if self.profile:
            return f"{self.cli_def.key}[{self.profile}]"
        return self.cli_def.key

    # --- public API ------------------------------------------------

    def reload_from_text(self, toml_text: str) -> bool:
        parser = CliDefParser()
        new_cli_def = parser.parse_from_toml_text(toml_text)
        if new_cli_def is None:
            return False
        self.cli_def = new_cli_def
        self._build_runtime()
        return True

    def reload_from_file(self, path: str|None=None) -> bool:
        path = path or self._cli_def_file
        if path is None:
            return False
        parser = CliDefParser()
        try:
            new_cli_def = parser.parse_from_toml(path)
        except (FileNotFoundError, IsADirectoryError):
            return False
        if new_cli_def is None:
            return False
        self.cli_def = new_cli_def
        self._build_runtime()
        if path != self._cli_def_file:
            self._cli_def_file = path
        return True

    @property
    def result_store(self) -> ResultStore:
        return self._result_store

    @property
    def spec_type_completers(self) -> Mapping[str, SpecTypeCompleter]:
        return self._spec_type_completers

    def register_spec_type_completer(
            self,
            spec_type: str,
            completer: SpecTypeCompleter,
            ) -> None:
        if not isinstance(spec_type, str) or not spec_type:
            raise ValueError("spec_type must be a non-empty string")
        if not callable(completer):
            raise TypeError("completer must be callable")
        self._spec_type_completers[spec_type] = completer

    # --- execution -------------------------------------------------

    def execute_line(self, line: str) -> Any:
        #print(f"@@@ execute_line: {line}")
        return self.runner.run(line)

    # --- REPL ------------------------------------------------------
    def push_repl_mode(
            self,
            name:str,
            mode_handler: Callable[[CliSession, str], bool],
            prompt: str|None = None):
        self._mode_stack.append(
            ReplModeRecord(
                name=name,
                mode_handler=mode_handler,
                prompt=prompt,
            )
        )


    def pop_repl_mode(self):
        if len(self._mode_stack):
            self._mode_stack.pop()
            return True
        return False


    def _setup_initial_prompt(self, prompt: str|None):
        prompt = prompt or self.cli_def.prompt or self._DEFAULT_PROMPT
        self._initial_prompt = prompt


    def _make_prompt(self):
        segments = [
            self._prompt_renderer.render_text(
                self._initial_prompt.strip(),
                Style(bold=True, fg_color="cyan"),
            )
        ]
        segments.extend(
            self._prompt_renderer.render_text(
                (mode.prompt or mode.name).strip(),
                Style(bold=True, fg_color="yellow"),
            )
            for mode in self._mode_stack
        )
        return "".join(str(segment) for segment in segments) + " "


    def _read_line(self, prompt: str) -> str:
        if (
            not PROMPT_TOOLKIT_AVAILABLE
            or not sys.stdin.isatty()
            or _PromptSession is None
            or _ANSI is None
            or _CompleteStyle is None
        ):
            return input(prompt)
        if self._prompt_session is None:
            self._prompt_session = _PromptSession(
                complete_style=_CompleteStyle.MULTI_COLUMN,
                reserve_space_for_menu=4,
            )
        return self._prompt_session.prompt(
            _ANSI(prompt),
            completer=CliReplCompleter(self),
        )


    def _completion_candidates(
            self,
            completed_tokens: list[str],
        ) -> list[tuple[str, str]]:
        if completed_tokens and completed_tokens[0] == ":help":
            completed_tokens = completed_tokens[1:]
            include_builtins = False
        else:
            include_builtins = len(completed_tokens) == 0

        executable, remaining_tokens = self._resolve_completion_command(
            completed_tokens
        )
        used_option_names = self._used_option_names(remaining_tokens)

        candidates: list[tuple[str, str]] = []
        if include_builtins:
            candidates.extend(CliReplCompleter.BUILTIN_COMMANDS)

        for command in self._child_commands(executable):
            if command.visibility != "public":
                continue
            candidates.append((command.key, command.help or "command"))
            candidates.extend(
                (alias, command.help or "command")
                for alias in command.aliases
            )

        for argument in executable.arguments:
            if argument.has_bound_value:
                continue
            names = [argument.option] if argument.option else []
            names.extend(argument.aliases)
            if (
                argument.get_action() != "append"
                and any(name in used_option_names for name in names)
            ):
                continue
            candidates.extend(
                (name, argument.help or "option")
                for name in names
                if name
            )

        return list(dict.fromkeys(candidates))


    def _eval_completions(self, text: str):
        if _Completion is None:
            return
        if not text:
            candidates = self._eval_top_level_names()
            for name, description in candidates:
                yield _Completion(name, display_meta=description)
            return

        completion_text = self._eval_completion_fragment(text)
        key_match = self._eval_key_prefix(completion_text)
        if key_match is not None:
            container_text, quote, prefix = key_match
            container = self._resolve_eval_completion_target(container_text)
            if container is not None:
                for key in self._mapping_keys(container):
                    if isinstance(key, str) and key.startswith(prefix):
                        display = repr(key)
                        completion = key[len(prefix):] + quote + "]"
                        yield _Completion(
                            completion,
                            start_position=0,
                            display=display,
                            display_meta="mapping key",
                        )
            return

        dot_match = self._eval_attribute_prefix(completion_text)
        if dot_match is not None:
            target_text, prefix = dot_match
            target = self._resolve_eval_completion_target(target_text)
            if target is not None:
                for name in dir(target):
                    if (
                        name.startswith(prefix)
                        and (not name.startswith("_") or prefix.startswith("_"))
                    ):
                        yield _Completion(
                            name[len(prefix):],
                            start_position=0,
                            display=name,
                            display_meta=self._eval_attribute_description(target, name),
                        )
            return

        target = self._resolve_eval_completion_target(completion_text)
        if isinstance(target, ResultView):
            for name in target._completion_keys():
                yield _Completion(
                    f".{name}",
                    start_position=0,
                    display=name,
                    display_meta="result field",
                )
            return

        prefix_match = self._eval_identifier_prefix(completion_text)
        if prefix_match is not None:
            prefix = prefix_match
            for name, description in self._eval_top_level_names():
                if name.startswith(prefix):
                    yield _Completion(
                        name[len(prefix):],
                        start_position=0,
                        display=name,
                        display_meta=description,
                    )


    def _eval_top_level_names(self) -> list[tuple[str, str]]:
        context = self._repl_eval_context()
        candidates = [
            (name, type(value).__name__)
            for name, value in sorted(context.items())
            if not name.startswith("__")
        ]
        candidates.extend(
            (name, "safe builtin")
            for name in sorted(self.SAFE_BUILTINS)
        )
        candidates.extend(
            (name, "keyword")
            for name in keyword.kwlist
        )
        return list(dict.fromkeys(candidates))


    @staticmethod
    def _eval_identifier_prefix(text: str) -> str | None:
        match = re.search(r"([A-Za-z_]\w*)$", text)
        return match.group(1) if match else None


    @staticmethod
    def _eval_completion_fragment(text: str) -> str:
        match = re.search(r"(?:^|[,(]\s*)([^,()]*)$", text)
        return match.group(1) if match else text


    @staticmethod
    def _eval_attribute_prefix(text: str) -> tuple[str, str] | None:
        match = re.search(r"(.+)\.([A-Za-z_]\w*)?$", text)
        if match is None:
            return None
        return match.group(1), match.group(2) or ""


    @staticmethod
    def _eval_key_prefix(text: str) -> tuple[str, str, str] | None:
        match = re.search(
            r"(.+)\[\s*([\"'])([^\"']*)$",
            text,
        )
        if match is None:
            return None
        return match.group(1), match.group(2), match.group(3)


    def _resolve_eval_completion_target(self, text: str) -> Any | None:
        try:
            node = ast.parse(
                self._normalize_repl_eval_expression(text),
                mode="eval",
            ).body
            return self._resolve_eval_ast(node)
        except (SyntaxError, AttributeError, KeyError, IndexError, TypeError):
            return None


    def _resolve_eval_ast(self, node: ast.AST) -> Any:
        context = self._repl_eval_context()
        if isinstance(node, ast.Name):
            if node.id in context:
                return context[node.id]
            if node.id in self.SAFE_BUILTINS:
                return self.SAFE_BUILTINS[node.id]
            raise AttributeError(node.id)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Attribute):
            return getattr(self._resolve_eval_ast(node.value), node.attr)
        if isinstance(node, ast.Subscript):
            target = self._resolve_eval_ast(node.value)
            index = self._resolve_eval_ast(node.slice)
            return target[index]
        if (
            isinstance(node, ast.UnaryOp)
            and isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Constant)
            and isinstance(node.operand.value, (int, float))
        ):
            return -node.operand.value
        raise TypeError(f"Unsupported completion expression: {type(node).__name__}")


    @staticmethod
    def _mapping_keys(value: Any) -> list[Any]:
        if isinstance(value, dict):
            return list(value)
        try:
            return list(value)
        except (TypeError, AttributeError):
            return []


    @staticmethod
    def _eval_attribute_description(target: Any, name: str) -> str:
        try:
            value = getattr(target, name)
        except (AttributeError, TypeError):
            return type(target).__name__
        return "method" if callable(value) else type(value).__name__


    @staticmethod
    def _used_option_names(tokens: list[str]) -> set[str]:
        return {
            token.split("=", 1)[0]
            for token in tokens
            if token.startswith("-")
        }


    def _resolve_completion_command(
            self,
            completed_tokens: list[str],
        ) -> tuple[Any, list[str]]:
        executable = self.runner.cli_def_resolved
        index = 0
        while index < len(completed_tokens):
            commands = [
                command
                for command in self._child_commands(executable)
                if command.visibility == "public"
            ]
            key = completed_tokens[index]
            match = next(
                (
                    command
                    for command in commands
                    if command.key == key or key in command.aliases
                ),
                None,
            )
            if match is None:
                break
            executable = match
            index += 1
        return executable, completed_tokens[index:]


    @staticmethod
    def _value_argument(
            executable: Any,
            remaining_tokens: list[str],
            word_before_cursor: str,
        ) -> tuple[Any | None, str]:
        value_arguments = list(executable.arguments)
        if "=" in word_before_cursor:
            option, prefix = word_before_cursor.split("=", 1)
            argument = next(
                (
                    candidate
                    for candidate in value_arguments
                    if option == candidate.option or option in candidate.aliases
                ),
                None,
            )
            return argument, prefix

        if remaining_tokens:
            option = remaining_tokens[-1]
            argument = next(
                (
                    candidate
                    for candidate in value_arguments
                    if (
                        option == candidate.option
                        or option in candidate.aliases
                    )
                    and not candidate.is_flag
                ),
                None,
            )
            if argument is not None:
                return argument, word_before_cursor

        positional_arguments = [
            argument
            for argument in value_arguments
            if argument.option is None
        ]
        if (
            (word_before_cursor or remaining_tokens)
            and not word_before_cursor.startswith("-")
            and positional_arguments
            and CliSession._can_complete_positionally(
                executable,
                remaining_tokens,
            )
        ):
            return positional_arguments[0], word_before_cursor
        return None, ""


    @staticmethod
    def _path_value_argument(
            executable: Any,
            remaining_tokens: list[str],
            word_before_cursor: str,
        ) -> tuple[Any | None, str]:
        argument, prefix = CliSession._value_argument(
            executable,
            remaining_tokens,
            word_before_cursor,
        )
        if (
            argument is not None
            and argument.spec_type is not None
            and argument.spec_type.base_type == "posix_path"
            and argument.spec_type.exists is True
        ):
            return argument, prefix
        return None, ""


    @staticmethod
    def _can_complete_positionally(
            executable: Any,
            remaining_tokens: list[str],
        ) -> bool:
        option_mapping = {
            name: argument
            for argument in executable.arguments
            for name in ([argument.option] + list(argument.aliases))
            if argument.option is not None and name is not None
        }
        positional_value_count = 0
        index = 0
        while index < len(remaining_tokens):
            token = remaining_tokens[index]
            option_name = token.split("=", 1)[0]
            argument = option_mapping.get(option_name)
            if argument is not None:
                if not argument.is_flag and "=" not in token:
                    index += 1
            elif not token.startswith("-"):
                positional_value_count += 1
            index += 1
        return positional_value_count == 0


    @staticmethod
    def _child_commands(executable: Any):
        return getattr(
            executable,
            "commands",
            getattr(executable, "subcommands", ()),
        )


    def repl(self, prompt: str|None = None):
        self._setup_initial_prompt(prompt)
        while True:
            prompt = self._make_prompt()
            try:
                line = self._read_line(prompt).strip()
            except EOFError:
                print()
                if not self.pop_repl_mode():
                    break
            except KeyboardInterrupt:
                print(self._prompt_renderer.render_text(
                    "<Ctrl-C>",
                    Style(fg_color="yellow"),
                ))
                if not self.pop_repl_mode():
                    break

            if len(self._mode_stack):
                self._mode_stack[-1].mode_handler(self, line)
                continue

            if not line:
                continue

            try:
                if self._handle_builtin(line):
                    continue
            except EOFError:
                print()
                break

            try:
                before_result_len = self.result_store.len()
                self.execute_line(line)
                after_result_len = self.result_store.len()
                if after_result_len != before_result_len:
                    self.result_store.set_last_input(line)
                    print()
                    print(self._prompt_renderer.render_text(
                        f"-> out[{after_result_len-1}]",
                        Style(fg_color="green"),
                    ))
            except Exception as e:
                print(self._prompt_renderer.render_text(
                    f"[error] {e}",
                    Style(fg_color="red"),
                ))
            except SystemExit: # parse error
                print(self._prompt_renderer.render_text(
                    "Parse Error",
                    Style(fg_color="red"),
                ))
                continue


    # --- built-in commands -----------------------------------------

    def _handle_builtin(self, line: str) -> bool:
        if line == ">":
            self.push_repl_mode(
                "eval",
                lambda _, x: self._eval_mode(x),
                "eval>> "
            )
            return True
        if line.startswith(">"):
            possible_expr = line[1:].strip()
            if possible_expr:
                try:
                    evaluated = self._repl_eval_expression(possible_expr)
                    pprint.pprint(evaluated)
                except Exception as e:
                    print(self._prompt_renderer.render_text(
                        f"Error: {type(e).__name__}: {e}",
                        Style(fg_color="red"),
                    ))
                return True
            return False

        explicit_builtin = line.startswith(":")
        builtin_line = line[1:] if explicit_builtin else line
        command, _, argument = builtin_line.partition(" ")
        if (
            not explicit_builtin
            and (
                command not in ("help", "exit", "quit")
                or self._has_application_command(command)
            )
        ):
            return False

        if command in ("exit", "quit"):
            raise EOFError()

        if command == "help":
            command_path = argument.split()
            self.runner.show_repl_help(command_path)
            return True

        if command == "reload":
            if argument:
                print(self._prompt_renderer.render_text(
                    "Usage: :reload",
                    Style(fg_color="red"),
                ))
                return True
            if self.reload_from_file():
                print(self._prompt_renderer.render_text(
                    "[reloaded]",
                    Style(fg_color="green"),
                ))
            return True

        if command == "load":
            if not argument:
                print(self._prompt_renderer.render_text(
                    "Usage: :load path",
                    Style(fg_color="red"),
                ))
                return True
            path_parts = shlex.split(argument)
            if len(path_parts) != 1:
                print(self._prompt_renderer.render_text(
                    "Usage: :load path",
                    Style(fg_color="red"),
                ))
                return True
            path = path_parts[0]
            if self.reload_from_file(path):
                print(self._prompt_renderer.render_text(
                    f"[loaded] {path}",
                    Style(fg_color="green"),
                ))
            return True

        if command == "save":
            try:
                self._save_journal(
                    f"save {argument}" if argument else "save"
                )
            except (OSError, ValueError) as exc:
                print(self._prompt_renderer.render_text(
                    f"[error] Could not save journal: {exc}",
                    Style(fg_color="red"),
                ))
            return True

        if command == "eval" and not argument:
            self.push_repl_mode(
                "eval",
                lambda _, x: self._eval_mode(x),
                "eval>> "
            )
            return True

        if command == "eval" and argument:
            possible_expr = argument.strip()
            logging.debug(f"@@@ possible_expr={possible_expr!r}")
            try:
                evaluated = self._repl_eval_expression(possible_expr)
                pprint.pprint(evaluated)
            except Exception as e:
                print(self._prompt_renderer.render_text(
                    f"Error: {type(e).__name__}: {e}",
                    Style(fg_color="red"),
                ))
            return True

        print(self._prompt_renderer.render_text(
            f"Unknown REPL command: :{command}",
            Style(fg_color="red"),
        ))
        return True


    def _has_application_command(self, name: str) -> bool:
        return any(
            command.key == name or name in command.aliases
            for command in self.runner.cli_def_resolved.commands
        )


    def _save_journal(self, line: str) -> Path:
        parts = shlex.split(line)
        if len(parts) > 2:
            raise ValueError("Usage: save [path]")
        path = Path(parts[1] if len(parts) == 2 else self._DEFAULT_JOURNAL_PATH)
        with path.open("w", encoding="utf-8") as journal:
            for record in self.result_store.journal_records():
                json.dump(
                    self._journal_json_value(record),
                    journal,
                    ensure_ascii=False,
                    sort_keys=False,
                )
                journal.write("\n")
        print(self._prompt_renderer.render_text(
            f"[saved] {path}",
            Style(fg_color="green"),
        ))
        return path


    @classmethod
    def _journal_json_value(cls, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, Mapping):
            return {
                str(key): cls._journal_json_value(item)
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple, set, frozenset)):
            return [cls._journal_json_value(item) for item in value]
        return repr(value)


    # --- eval mode  ------------------------------------------------------

    def _eval_mode(self, line: str):
        possible_expr = line.strip()
        if len(line) == 0:
            self.pop_repl_mode()
            return True

        logging.debug(f"@@@ possible_expr={possible_expr!r}")
        try:
            evaluated = self._repl_eval_expression(possible_expr)
            pprint.pprint(evaluated)
            if self._should_store_eval_result(possible_expr):
                self._store_eval_result(evaluated, possible_expr)
        except Exception as e:
            print(self._prompt_renderer.render_text(
                f"Error: {type(e).__name__}: {e}",
                Style(fg_color="red"),
            ))
        return True


    @staticmethod
    def _should_store_eval_result(expression: str) -> bool:
        try:
            node = ast.parse(
                CliSession._normalize_repl_eval_expression(expression),
                mode="eval",
            ).body
        except SyntaxError:
            return False
        return not isinstance(
            node,
            (ast.Name, ast.Constant, ast.Attribute, ast.Subscript),
        )


    def _store_eval_result(
            self,
            value: Any,
            input_line: str | None = None,
            ) -> CliHandlerResult:
        result = CliHandlerResult(
            defpath="/cli-def/repl/eval",
            data=value,
            message="eval result",
        )
        self.result_store.add(result, input_line=input_line)
        print()
        print(self._prompt_renderer.render_text(
            f"-> out[{self.result_store.len()-1}]",
            Style(fg_color="green"),
        ))
        return result


    def _repl_eval_context(self):
        out_views = [ResultView(r) for r in self.result_store.all()]
        last_result = self.result_store.last()
        last_out_value = None
        if last_result is not None:
            last_out_value = (
                ResultView(last_result)
                if isinstance(last_result.data, Mapping)
                else last_result.data
            )
        return {
            "raw_out": self.result_store.all_data(),
            "out": out_views,
            "In": self.result_store.all_inputs(),
            "in": self.result_store.all_inputs(),
            "_": last_out_value,
        }


    @staticmethod
    def _normalize_repl_eval_expression(expr: str) -> str:
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(expr).readline))
        except (tokenize.TokenError, IndentationError):
            return expr
        normalized = []
        for index, token in enumerate(tokens):
            if (
                token.type == tokenize.NAME
                and token.string == "in"
                and index + 1 < len(tokens)
                and tokens[index + 1].type == tokenize.OP
                and tokens[index + 1].string == "["
            ):
                token = tokenize.TokenInfo(
                    token.type,
                    "In",
                    token.start,
                    token.end,
                    token.line,
                )
            normalized.append(token)
        return tokenize.untokenize(normalized)


    def _repl_eval_expression(self, expr):
        context = self._repl_eval_context()
        return eval(
            self._normalize_repl_eval_expression(expr),
            self.SAFE_GLOBALS,
            context,
        )
