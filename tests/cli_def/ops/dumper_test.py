from pathlib import Path

from cli_def.core.models import (
    CliDef,
    ResolvedCliDef,
)
from cli_def.core.parser import CliDefParser
from cli_def.core.resolver import CliDefResolver
from cli_def.ops import CliDefDumper


def data_path() -> Path:
    return Path(__file__).parent.parent.parent / "data"


def prepare_cli_defs():
    raw = CliDefParser().parse_from_toml(data_path() / "cli_def_simple.toml")
    resolved = CliDefResolver().resolve(raw)
    assert isinstance(raw, CliDef)
    assert isinstance(resolved, ResolvedCliDef)
    return raw, resolved


def test_dump_tree_raw_and_resolved_columns():
    raw, resolved = prepare_cli_defs()

    raw_rows = CliDefDumper.dump_tree(
        raw,
        col_keys=[
            CliDefDumper.COL_KEY,
            CliDefDumper.COL_CLS,
            CliDefDumper.COL_OPTION,
            CliDefDumper.COL_MULT,
            CliDefDumper.COL_TYPE,
            CliDefDumper.COL_CHOICES,
        ],
    )

    assert len(raw_rows) == 5
    assert raw_rows[0].get_raw_value("key") == "SimpleCLI"
    assert raw_rows[0].get_raw_value("cls") == "cli"
    assert raw_rows[1].get_raw_value("key") == "  positional_param1"
    assert raw_rows[1].get_raw_value("cls") == "arg"
    assert raw_rows[1].get_raw_value("mult") == "1"
    assert raw_rows[2].get_raw_value("option") == "--option"
    assert raw_rows[3].get_raw_value("mult") is None
    assert raw_rows[4].get_raw_value("choices") == "[a, b, c]"

    resolved_rows = CliDefDumper.dump_tree(
        resolved,
        col_keys=[
            CliDefDumper.COL_KEY,
            CliDefDumper.COL_BOUND,
            CliDefDumper.COL_CHOICES,
        ],
    )
    assert resolved_rows[0].get_raw_value("bound") is None
    assert resolved_rows[4].get_raw_value("choices") == "[a, b, c]"


def test_dump_supports_full_help_and_resolved_modes():
    raw, resolved = prepare_cli_defs()

    full = CliDefDumper.dump(raw)
    assert "#" in full.column_mapping
    assert CliDefDumper.COL_BIND in full.column_mapping
    assert full.row_records[0].row_type.name == "HEADER"

    help_table = CliDefDumper.dump(resolved, as_help=True, as_resolved=True)
    assert CliDefDumper.COL_BOUND in help_table.column_mapping
    assert CliDefDumper.COL_ENTRYPOINT not in help_table.column_mapping
    assert help_table.row_records

    for cls in (
        type(raw),
        type(raw.arguments[0]),
    ):
        assert CliDefDumper.to_short_cls(cls) in ("cli", "arg")


def test_dump_help_omits_hidden_command_subtree():
    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "Tool",
            "public": {"help": "Public"},
            "plumbing": {
                "visibility": "hidden",
                "inspect": {},
            },
        },
    })
    resolved = CliDefResolver().resolve(raw)

    full = CliDefDumper.dump(resolved, as_resolved=True)
    help_table = CliDefDumper.dump(
        resolved,
        as_help=True,
        as_resolved=True,
    )
    full_keys = [row.get_raw_value("key") for row in full.row_records[1:-1]]
    help_keys = [row.get_raw_value("key") for row in help_table.row_records[1:-1]]

    assert "  plumbing" in full_keys
    assert "    inspect" in full_keys
    assert "  plumbing" not in help_keys
    assert "    inspect" not in help_keys


def test_dump_pretty_prints_lines_and_returns_table():
    _, resolved = prepare_cli_defs()
    lines = []

    table = CliDefDumper.dump_pretty(
        resolved,
        as_help=True,
        as_resolved=True,
        print_func=lines.append,
        row_offset=2,
    )

    assert table is not None
    assert lines
    assert all(line.startswith("  ") for line in lines)
