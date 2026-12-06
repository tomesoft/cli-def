from __future__ import annotations

from collections.abc import Iterator, Mapping
from types import MappingProxyType
from typing import Any


class ParamsView(Mapping[str, Any]):
    """Read-only snapshot of parameter bindings; contained values are not copied."""

    __slots__ = ("_values",)

    def __init__(self, values: Mapping[str, Any] | None = None):
        object.__setattr__(
            self, "_values", MappingProxyType(dict(values) if values is not None else {})
        )

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("ParamsView is read-only")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("ParamsView is read-only")

    def __getitem__(self, key: str) -> Any:
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __getattr__(self, name: str) -> Any:
        try:
            return self._values[name]
        except KeyError:
            raise AttributeError(
                f"{type(self).__name__!s} object has no attribute {name!r}"
            ) from None

    def __repr__(self) -> str:
        return f"ParamsView({dict(self._values)!r})"
