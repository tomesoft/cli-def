import logging

import pytest

from cli_def.core.parser import CliDefParser
from cli_def.runtime import CliRunner


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_included_inheritance_reaches_handler_with_bound_arguments(
    backend, tmp_path, monkeypatch
):
    if backend == "click":
        pytest.importorskip("click")
    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)

    (tmp_path / "base.toml").write_text("""
[cli]
key = "Base"

[cli._template]
args = [
  {key = "target", type = "str"},
  {key = "mode", option = "--mode", type = "str", default = "default"},
  {key = "verbose", option = "--verbose", is_flag = true},
]

[cli.A]
inherit_from = ["_template"]
bind = {target = "from-a"}
""", encoding="utf-8")
    source = tmp_path / "cli.toml"
    source.write_text("""
[cli]
key = "Example"
include = ["base.toml"]

[cli.B]
inherit_from = ["A"]
bind = {target = "from-b"}
""", encoding="utf-8")

    cli_def = CliDefParser().parse_from_toml(source)
    assert cli_def is not None
    events = []

    def handler(event):
        events.append(event)
        return event.params

    runner = CliRunner(cli_def, fallback_handler=handler, default_backend=backend)
    result = runner.run(["B", "--mode", "fast", "--verbose", "--unknown"])

    assert result.exit_code == 0
    assert len(result.results) == 1
    assert result.results[0].defpath == "/Example/B"
    assert result.results[0].data == {
        "target": "from-b",
        "mode": "fast",
        "verbose": True,
    }
    assert len(events) == 1
    assert events[0].path == ["Example", "B"]
    assert events[0].extra_args == ["--unknown"]

    command_a = runner.cli_def_resolved.find_by_defpath("/Example/A")
    command_b = runner.cli_def_resolved.find_by_defpath("/Example/B")
    assert command_a is not None and command_b is not None
    assert command_a.arguments[0].bound_value == "from-a"
    assert command_b.arguments[0].bound_value == "from-b"
    assert command_a.arguments[0] is not command_b.arguments[0]
    assert command_a.arguments[0].defpath == "/Example/A/target"


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_missing_required_argument_does_not_invoke_handler(backend, monkeypatch):
    if backend == "click":
        pytest.importorskip("click")
    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)
    cli_def = CliDefParser().parse_from_toml_text("""
[cli]
key = "Example"

[cli.run]
args = [{key = "target", type = "str"}]
""")
    assert cli_def is not None
    events = []
    runner = CliRunner(cli_def, fallback_handler=events.append, default_backend=backend)

    if backend == "argparse":
        with pytest.raises(SystemExit) as exc:
            runner.run(["run"])
        assert exc.value.code == 2
    else:
        result = runner.run(["run"])
        assert result.exit_code == 2
        assert result.results == []
    assert events == []
