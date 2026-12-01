# cli_def/core/resolver/resolver.py
from __future__ import annotations
from typing import Mapping, Any, Sequence
from copy import copy
from importlib import resources
import logging
import tomllib

from ..models.raw import (
    CliDefNode,
    ExecutableNode,
    CliDef,
    CommandDef,
    ArgumentDef,
)

from ..models.resolved import (
    ResolvedCliDefNode,
    ResolvedExecutableNode,
    ResolvedCliDef,
    ResolvedCommandDef,
    ResolvedArgumentDef,
)
from ..models.common.spec_type_def import SpecTypeDef
from ..models.spec_type import resolve_spec_type_definitions

from ..parser import CliDefParser
from ..validator.validator import argument_combination_error

class CliDefResolver:

    def __init__(self, *, validate_combinations: bool = True):
        self.defpath_mapping: dict[str, CliDefNode]|None = None
        self._resolving_commands: set[int] = set()
        self._spec_types: Mapping[str, SpecTypeDef] = {}
        self._validate_combinations = validate_combinations

    def resolve_include(self, cli_def: CliDef) -> CliDef:

        if not cli_def.include:
            return cli_def

        parser = CliDefParser()
        builtin_specs = {}
        local_includes = []
        for include in cli_def.include:
            if include.startswith("builtin:"):
                if include != "builtin:spec_types.toml":
                    raise ValueError(f"Unknown builtin include: {include!r}")
                resource = resources.files("cli_def").joinpath("resources", "spec_types.toml")
                with resource.open("rb") as file:
                    mapping = tomllib.load(file)
                specs = parser.parse_spec_types(mapping.get("spec_types", {}))
                for name, spec in specs.items():
                    if name in builtin_specs:
                        raise ValueError(f"Duplicate spec type: {name!r} in {include}")
                    builtin_specs[name] = spec
            else:
                local_includes.append(include)

        paths = []
        if local_includes and cli_def.source is None:
            logging.warning("Could not resolve local includes due to no source specified.")
        elif local_includes and cli_def.source is not None:
            basepath = cli_def.source.parent
            logging.debug(f"@@@@ include base path = {basepath}")
            for file in local_includes:
                path = basepath / file
                logging.debug(f"@@@@ include path = {path}")
                if not path.exists():
                    logging.warning(f"Could not resolve include: file not found: {path}")
                    continue
                if path == cli_def.source:
                    continue
                paths.append(path)

            paths.append(cli_def.source)
            cli_def_merged = parser.parse_from_tomls(paths)
            if cli_def_merged is None:
                logging.warning("Could not merge includes")
            else:
                cli_def = cli_def_merged

        if builtin_specs:
            for name in builtin_specs:
                if name in cli_def.spec_types:
                    raise ValueError(f"Duplicate spec type: {name!r} in builtin include")
            cli_def = copy(cli_def)
            cli_def._spec_types = {**cli_def.spec_types, **builtin_specs}
        return cli_def



    def resolve(self, cli_def: CliDef) -> ResolvedCliDef:

        tmp_cliDef = CliDef(key=cli_def.key)
        cli_def_base = cli_def

        # 1) resolve_include
        cli_def = self.resolve_include(cli_def_base)
        self._spec_types = resolve_spec_type_definitions(cli_def.spec_types)


        self.defpath_mapping = {
            node.defpath: node
            for node in cli_def.iter_all_nodes()
        }

        resolved_commands: list[ResolvedCommandDef] = []
        resolved_args: list[ResolvedArgumentDef] = []
        
        tmp_cliDef.override_with(cli_def)
        for node in cli_def.iter_children():
            if isinstance(node, CommandDef):
                resolved_cmdDef = self.resolve_commandDef(node)
                if resolved_cmdDef:
                    resolved_commands.append(resolved_cmdDef)
            elif isinstance(node, ArgumentDef):
                resolved_argDef = self.resolve_argumentDef(node)
                if resolved_argDef:
                    resolved_args.append(resolved_argDef)

        # # parameter binding
        # self.bind_parameters(tmp_cliDef, resolved_args)

        resolved_cliDef = ResolvedCliDef(
            key=cli_def.key,
            definition=cli_def,
            commands=resolved_commands,
            arguments=resolved_args,
            entrypoint=tmp_cliDef.entrypoint,
            extra_defs=tmp_cliDef.extra_defs,
            help=tmp_cliDef.help,
            bound_params=tmp_cliDef.bind,
            group=tmp_cliDef.group,
            prompt=tmp_cliDef.prompt,
            spec_types=self._spec_types,
        )

        return resolved_cliDef


    def resolve_commandDef(self, cmdDef: CommandDef) -> ResolvedCommandDef|None:
        if cmdDef.is_template:
            return None
        if id(cmdDef) in self._resolving_commands:
            logging.warning(f"Cyclic inheritance detected at CommandDef({cmdDef.defpath})")
            return None

        self._resolving_commands.add(id(cmdDef))
        try:
            return self._resolve_commandDef(cmdDef)
        finally:
            self._resolving_commands.discard(id(cmdDef))

    def _resolve_commandDef(self, cmdDef: CommandDef) -> ResolvedCommandDef|None:
        tmp_cmdDef = CommandDef(cmdDef.key)

        new_arg_def_mapping: dict[str, ResolvedArgumentDef] = {}

        # 1) apply from predecessors
        for predecessor in self.get_predecessors(cmdDef):
            tmp_cmdDef.override_with(predecessor)

            if predecessor.is_template:
                for arg in predecessor.arguments:
                    resolved_argDef = self.resolve_argumentDef(arg)
                    new_arg_def_mapping[resolved_argDef.key] = resolved_argDef
            else:
                resolved_predecessor = self.resolve_commandDef(predecessor)
                if resolved_predecessor is not None:
                    if resolved_predecessor.help is not None:
                        tmp_cmdDef._help = resolved_predecessor.help
                    if resolved_predecessor.entrypoint is not None:
                        tmp_cmdDef._entrypoint = resolved_predecessor.entrypoint
                    if resolved_predecessor.group is not None:
                        tmp_cmdDef._group = resolved_predecessor.group
                    if resolved_predecessor.bound_params:
                        tmp_cmdDef._bind.update(resolved_predecessor.bound_params)
                    tmp_cmdDef._extra_defs.update(resolved_predecessor.extra_defs)

                    for arg in resolved_predecessor.arguments:
                        resolved_argDef = self.copy_resolved_argument(arg)
                        new_arg_def_mapping[resolved_argDef.key] = resolved_argDef

        resolved_subcommands: list[ResolvedCommandDef] = []
        # 2) apply from children
        for node in cmdDef.iter_children():
            if isinstance(node, CommandDef):
                resolved_subCmdDef = self.resolve_commandDef(node)
                if resolved_subCmdDef:
                    resolved_subcommands.append(resolved_subCmdDef)
            elif isinstance(node, ArgumentDef):
                resolved_argDef = self.resolve_argumentDef(node)
                if resolved_argDef:
                    new_arg_def_mapping[resolved_argDef.key] = resolved_argDef

        # 3) parameter binding
        # self.bind_parameters(tmp_cmdDef)

        tmp_cmdDef.override_with(cmdDef)

        # print(f"cmdDef.key:{cmdDef.key}, cmdDef.help:{cmdDef.help}")
        # print(f"tmp_cmdDef.key:{tmp_cmdDef.key}, tmp_cmdDef.help:{tmp_cmdDef.help}")

        # 4) pack into resolved
        resolved_cmdDef = ResolvedCommandDef(
            key=cmdDef.key,
            definition=cmdDef,
            help=tmp_cmdDef.help,
            entrypoint=tmp_cmdDef.entrypoint,
            group=tmp_cmdDef.group,
            aliases=tmp_cmdDef.aliases,
            visibility=tmp_cmdDef.visibility,
            bound_params=tmp_cmdDef.bind,
            subcommands=resolved_subcommands,
            arguments=[arg for _, arg in new_arg_def_mapping.items()],
        )

        return resolved_cmdDef


    def copy_resolved_argument(self, arg: ResolvedArgumentDef) -> ResolvedArgumentDef:
        kwargs = dict(
            definition=arg.definition,
            help=arg.help,
            dest=arg.dest,
            option=arg.option,
            aliases=arg.aliases,
            type=arg.type,
            mult=arg.mult,
            choices=arg.choices,
            default=arg.default,
            is_flag=arg.is_flag,
            spec_type=arg.spec_type,
            extra_defs=arg.extra_defs,
        )
        if arg.has_bound_value:
            kwargs["bound_value"] = arg.bound_value
        return ResolvedArgumentDef(arg.key, **kwargs)


    def resolve_argumentDef(self, argDef: ArgumentDef) -> ResolvedArgumentDef:
        combination_error = argument_combination_error(argDef)
        if self._validate_combinations and combination_error is not None:
            raise ValueError(f"{argDef.defpath}: {combination_error}")
        #known, remaining = ResolvedArgumentDef.split_mapping(vars(argDef))
        spec_type = argDef.spec_type
        if spec_type is not None:
            spec_type = self._spec_types.get(spec_type.key, spec_type)
        choices = argDef.choices
        if spec_type is not None and spec_type.exists is True and argDef.is_flag:
            raise ValueError(f"Argument {argDef.key!r} cannot use path existence with a flag")
        if (spec_type is not None and (spec_type.min is not None or spec_type.max is not None)
                and argDef.is_flag):
            raise ValueError(f"Argument {argDef.key!r} cannot use numeric range with a flag")
        if spec_type is not None and spec_type.choices is not None:
            if argDef.is_flag:
                raise ValueError(f"Argument {argDef.key!r} cannot use spec type choices with a flag")
            if choices is None:
                choices = spec_type.choices
            elif any(
                choice not in spec_type.choices
                or (spec_type.base_type == "num"
                    and (isinstance(choice, bool) or not isinstance(choice, int)))
                for choice in choices
            ):
                raise ValueError(
                    f"Argument {argDef.key!r} choices must be a subset of spec type {spec_type.key!r}"
                )
        resolved_argDef = ResolvedArgumentDef(
            argDef.key,
            definition=argDef,
            help=argDef.help,
            dest=argDef.dest,
            option=argDef.option,
            aliases=argDef.aliases,
            type=argDef.type,
            mult=argDef.mult,
            choices=choices,
            default=argDef.default,
            is_flag=argDef.is_flag,
            spec_type=spec_type,
            extra_defs=argDef.extra_defs,
            )
        #print(f"@@@@ resolve_argumentDef remaining: {remaining}")

        return resolved_argDef


    def resolve_predecessor(self, cmdDef: CommandDef, keyOrPath: str) -> CommandDef|None:
        if keyOrPath.startswith("/") and self.defpath_mapping: # means full path specified
            node = self.defpath_mapping.get(keyOrPath, None)
            if node is None:
                return None
            if isinstance(node, CommandDef):
                assert node != cmdDef
                assert node.key != cmdDef.key
                return node
            return None

        return self.resolve_relpath(cmdDef, keyOrPath)

    
    def resolve_relpath(self, cmdDef: CommandDef, keyOrPath: str) -> CommandDef|None:
        parent = cmdDef.parent
        if "/" in keyOrPath: # relpath specified
            elements = keyOrPath.split("/")
            for elem in elements[:-1]:
                if elem == ".":
                    continue
                if elem == "..":
                    if parent is not None:
                        parent = parent.parent
                    else:
                        logging.warning("Could not reach parent further more")
                        return None
                else:
                    logging.warning("relpath not supported except '..'")
                    return None
            keyOrPath = elements[-1]
        if parent:
            for node in parent.iter_children():
                if node == cmdDef:
                    continue
                if node.key == cmdDef.key:
                    continue
                if isinstance(node, CommandDef) and node.key == keyOrPath:
                    return node
        return None


    def get_predecessors(self, cmdDef: CommandDef) -> Sequence[CommandDef]:
        candidates: list[CommandDef] = []
        if cmdDef.inherit_from:
            for keyOrPath in cmdDef.inherit_from:
                if keyOrPath == "*":
                    candidates.extend(cmdDef.get_templates())
                    continue

                item = self.resolve_predecessor(cmdDef, keyOrPath)
                if item is not None and item._subcommands is None: # reject group
                    candidates.append(item)
                else:
                    logging.warning(f"Could not resolve predecessor entry `{keyOrPath}` in inherit_from of CommandDef({cmdDef.defpath})")

        # unique and apply override rule
        seen: set[CommandDef] = set()
        result: list[CommandDef] = []

        for item in reversed(candidates):
            if item not in seen:
                seen.add(item)
                result.append(item)

        result.reverse()
        
        return result


