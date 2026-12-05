# cli_def/runtime/result.py
from __future__ import annotations

from enum import Enum, auto
from dataclasses import dataclass
from typing import Any, Optional
from collections.abc import Mapping

from .event import CliEvent


@dataclass
class CliResult:
    results: list[CliHandlerResult]
    exit_code: int = 0

    def all_data(self) -> list[Any]:
        return [
            r.to_dict() if r else None
            for r in self.results
        ]


class CliHandlerResultKind(Enum):
    OK = auto()
    FAILED = auto()

    def __str__(self) -> str:
        return self.name


@dataclass
class CliHandlerResult:
    defpath: str
    kind: CliHandlerResultKind = CliHandlerResultKind.OK
    data: Any = None
    message: Optional[str] = None

    @classmethod
    def make_result(cls, event: CliEvent, message: str|None = None, data: Any = None, kind: CliHandlerResultKind = CliHandlerResultKind.OK) -> "CliHandlerResult":
        return cls(
            defpath=event.command.defpath,
            kind=kind,
            data=data,
            message=message
        )

    @classmethod
    def make_error(cls, event: CliEvent, message: str|None = None, data: Any = None) -> "CliHandlerResult":
        return cls(
            defpath=event.command.defpath,
            kind=CliHandlerResultKind.FAILED,
            data=data,
            message=message
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "defpath": self.defpath,
            "kind": str(self.kind),
            "data": self.data,
            "message": self.message,
        }


class ResultStore:
    def __init__(self):
        self._results: list[CliHandlerResult] = []
        self._inputs: list[str | None] = []

    def add(self, result, input_line: str | None = None):
        self._results.append(result)
        self._inputs.append(input_line)

    def set_last_input(self, input_line: str):
        if not self._inputs:
            raise IndexError("Cannot attach input without a result")
        self._inputs[-1] = input_line

    def last(self):
        return self._results[-1] if self._results else None

    def get(self, index):
        return self._results[index]

    def all(self):
        return list(self._results)

    def all_inputs(self):
        return list(self._inputs)

    def journal_records(self):
        return [
            {
                "index": index,
                "input": input_line,
                "defpath": result.defpath,
                "kind": str(result.kind),
                "data": result.data,
                "message": result.message,
            }
            for index, (result, input_line) in enumerate(
                zip(self._results, self._inputs)
            )
        ]

    def len(self) -> int:
        return len(self._results)

    def all_data(self) -> list[Any]:
        return [
            r.to_dict() for r in self._results
        ]



# view object used in repl
class ResultView:
    def __init__(self, result: CliHandlerResult):
        self._r = result

    def __getitem__(self, key):
        return self._r.data[key]

    def __getattr__(self, name: str):
        data = self._r.data
        if isinstance(data, Mapping) and name in data:
            return data[name]
        raise AttributeError(
            f"{type(self).__name__!s} object has no attribute {name!r}"
        )

    def __dir__(self):
        names = set(super().__dir__())
        data = self._r.data
        if isinstance(data, Mapping):
            names.update(
                key
                for key in data
                if isinstance(key, str) and key.isidentifier()
            )
        return sorted(names)

    def _completion_keys(self) -> list[str]:
        data = self._r.data
        if not isinstance(data, Mapping):
            return []
        names = sorted(
            key
            for key in data
            if isinstance(key, str) and key.isidentifier()
        )
        names.extend(["get", "items", "keys", "values"])
        return sorted(set(names))

    def _require_mapping(self) -> Mapping:
        data = self._r.data
        if not isinstance(data, Mapping):
            raise TypeError(
                f"ResultView data is {type(data).__name__}, not a mapping"
            )
        return data

    def keys(self):
        return self._require_mapping().keys()

    def values(self):
        return self._require_mapping().values()

    def items(self):
        return self._require_mapping().items()

    def get(self, key, default=None):
        return self._require_mapping().get(key, default)

    @property
    def data(self):
        return self._r.data

    def __repr__(self):
        return repr(self._r.data)

    def __str__(self):
        return str(self._r.data)

    def __int__(self):
        return int(self._r.data)

    def __float__(self):
        return float(self._r.data)

    def __add__(self, other):
        return self._r.data + other

    def __radd__(self, other):
        return other + self._r.data

    def __sub__(self, other):
        return self._r.data - other

    def __rsub__(self, other):
        return other - self._r.data

    def __mul__(self, other):
        return self._r.data * other

    def __rmul__(self, other):
        return other * self._r.data

    def __eq__(self, other):
        if isinstance(other, ResultView):
            other = other._r.data
        return self._r.data == other

    def __lt__(self, other):
        if isinstance(other, ResultView):
            other = other._r.data
        return self._r.data < other

    def __le__(self, other):
        if isinstance(other, ResultView):
            other = other._r.data
        return self._r.data <= other

    def __gt__(self, other):
        if isinstance(other, ResultView):
            other = other._r.data
        return self._r.data > other

    def __ge__(self, other):
        if isinstance(other, ResultView):
            other = other._r.data
        return self._r.data >= other

    def __len__(self):
        data = self._r.data
        return len(data)

    def __bool__(self):
        data = self._r.data
        return bool(data)

    def __iter__(self):
        data = self._r.data
        return iter(data)

    def __contains__(self, item):
        data = self._r.data
        return item in data

