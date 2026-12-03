# cli_def/init.py
# package marker

from importlib.metadata import PackageNotFoundError, version

from .core.models import (
     CliDef,
)
from .core.parser import CliDefParser


try:
    __version__ = version("cli-def")
except PackageNotFoundError:
    __version__ = "0+unknown"


__all__ = [
    "CliDef",
    "CliDefParser",
    "__version__",
]