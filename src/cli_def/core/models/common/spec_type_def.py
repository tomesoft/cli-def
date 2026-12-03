from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Sequence


@dataclass(frozen=True)
class SpecTypeDef:
    """Declarative spec type definition; base_type is reserved metadata."""

    key: str
    regex_pattern: str | None = None
    base_type: Literal["any", "int", "num", "str", "posix_path"] | None = "any"
    choices: Sequence[str | int] | None = None
    min: int | None = None
    max: int | None = None
    exists: bool | None = None
    kind: Literal["file", "directory"] | None = None
    suffixes: Sequence[str] | None = None
    extends: str | None = None

    def __post_init__(self) -> None:
        if self.choices is not None:
            if isinstance(self.choices, (str, bytes)) or not isinstance(self.choices, Sequence):
                raise ValueError("spec type choices must be a sequence")
            object.__setattr__(self, "choices", tuple(self.choices))
        if self.suffixes is not None:
            if (isinstance(self.suffixes, (str, bytes))
                    or not isinstance(self.suffixes, Sequence)):
                raise ValueError("spec type suffixes must be a sequence")
            object.__setattr__(self, "suffixes", tuple(self.suffixes))

    @classmethod
    def from_reference(cls, value: str | SpecTypeDef) -> SpecTypeDef:
        if isinstance(value, str):
            return cls(key=value)
        if isinstance(value, cls):
            if (value.regex_pattern is not None or value.choices is not None
                    or value.min is not None or value.max is not None
                    or value.exists is not None or value.kind is not None
                    or value.suffixes is not None
                    or value.extends is not None
                    or value.base_type not in (None, "any")):
                raise ValueError("Argument spec_type must be a name-only reference")
            return value
        raise ValueError(f"Invalid spec_type reference: {value!r}")
