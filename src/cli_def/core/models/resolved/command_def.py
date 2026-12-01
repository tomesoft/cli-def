# cli_def/core/models/resolved/command_def.py
from __future__ import annotations
from typing import Iterable, Sequence, Mapping, Iterator, Any


from .resolved_node import ResolvedCliDefNode
from .executable_node import ResolvedExecutableNode
from .resolved_protocols import ResolvedCommandDefProtocol
from ..raw.command_def import CommandDef
from .argument_def import ResolvedArgumentDef



# --------------------------------------------------------------------------------
# ResolvedCommandDef
# a concrete class for command/subcommand representation of resolved model
# --------------------------------------------------------------------------------
class ResolvedCommandDef(
    ResolvedExecutableNode,
    ResolvedCommandDefProtocol
    ):

    _KNOWN_FIELDS = frozenset(
        ResolvedExecutableNode._KNOWN_FIELDS | {
        "aliases",
        "visibility",
    })

    def __init__(
            self,
            key: str,
            *,
            definition: CommandDef,
            help: str|None = None,
            parent: ResolvedCliDefNode|None = None,
            entrypoint: str|None = None,
            group: str|None = None,
            arguments: Iterable[ResolvedArgumentDef]|None = None,

            subcommands: Iterable[ResolvedCommandDef]|None = None,
            aliases: Iterable[str]|None = None,
            visibility: str = "public",

            bound_params: Mapping[str, Any]|None = None,

            extra_defs: Mapping[str, Any]|None = None,
        ):
        super().__init__(
            key,
            definition=definition,
            help=help,
            parent=parent,
            entrypoint=entrypoint,
            group=group,
            arguments=arguments,
            bound_params=bound_params,
            extra_defs=extra_defs
            )

        self._subcommands: list[ResolvedCommandDef]|None = list(subcommands) if subcommands is not None else None 
        self._aliases: list[str]|None = list(aliases) if aliases is not None else None
        if visibility not in ("public", "hidden"):
            raise ValueError(
                f"Invalid command visibility {visibility!r}; expected 'public' or 'hidden'"
            )
        self._visibility = visibility

        # fix subcommands' parents
        if self._subcommands:
            for n in self._subcommands:
                n._parent = self

    

    @property
    def aliases(self) -> Sequence[str]:
        return self._aliases or []

    @property
    def visibility(self) -> str:
        return self._visibility
    
    @property
    def subcommands(self) -> Sequence[ResolvedCommandDef]:
        return self._subcommands or []

    @property
    def is_leaf(self) -> bool:
        return self._subcommands is None or len(self._subcommands) == 0


    def iter_children(self) -> Iterator[ResolvedCliDefNode]:
        yield from super().iter_children()
        yield from self.subcommands or []


    def get_command_sequence(self) -> Sequence[str]:
        key_seq = []
        node = self
        while node is not None:
            key_seq.append(node.key)
            node = node.parent
        return list(reversed(key_seq))
