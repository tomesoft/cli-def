import argparse
import logging

import pytest

from cli_def.core.models import ResolvedCliDef
from cli_def.core.parser import CliDefParser
from cli_def.core.resolver import CliDefResolver
from cli_def.runtime import (
    CliDispatcher,
    CliEvent,
    CliHandlerResult,
    CliHandlerResultKind,
    CliRunner,
    CliRuntimeContext,
    PreDispatchError,
)


def prepare_cli_def():
    from pathlib import Path

    path = Path(__file__).parent.parent.parent / "data" / "cli_def_command.toml"
    raw = CliDefParser().parse_from_toml(path)
    resolved = CliDefResolver().resolve(raw)
    assert isinstance(resolved, ResolvedCliDef)
    return resolved


def test_dispatcher_normalizes_fixed_and_bound_parameters():
    resolved = prepare_cli_def()
    dispatcher = CliDispatcher(resolved)
    command2 = resolved.find_by_defpath("/MyCLI/command2")
    command4 = resolved.find_by_defpath("/MyCLI/command4")

    assert dispatcher._normalize(command2, {
        "positional_param1": ["value"],
        "choice_option": ["a"],
    }) == {
        "positional_param1": "value",
        "choice_option": ["a"],
    }

    assert dispatcher._normalize(command4, {"choice_option": "c"}) == {
        "choice_option": "c",
        "positional_param1": "fixed",
    }


@pytest.mark.parametrize(
    "backend,expected,omitted",
    [("argparse", ["one", "two"], None), ("click", ("one", "two"), ())],
)
def test_repeatable_option_reaches_handler(backend, expected, omitted):
    if backend == "click":
        pytest.importorskip("click")
    raw = CliDefParser().parse_from_mapping({
        "cli": {
            "key": "tool",
            "run": {"args": [{
                "key": "exclude",
                "option": "--exclude",
                "mult": "1",
                "action": "append",
            }]},
        },
    })
    assert raw is not None
    seen = []
    runner = CliRunner(raw, default_backend=backend,
                       fallback_handler=lambda event: seen.append(event.params["exclude"]))

    assert runner.run(["run", "--exclude", "one", "--exclude", "two"]).exit_code == 0
    assert runner.run(["run"]).exit_code == 0
    assert seen == [expected, omitted]


def test_dispatcher_dispatches_click_event_and_normalizes_result():
    resolved = prepare_cli_def()
    captured = []

    def dry_run(event):
        captured.append(event)
        return {"ok": True}

    ctx = CliRuntimeContext(backend="click")
    dispatcher = CliDispatcher(resolved, dry_run_handler=dry_run)

    result = dispatcher._dispatch(
        "/MyCLI/command4",
        {"choice_option": "b"},
        extra_args=["extra"],
        ctx=ctx,
    )

    assert len(captured) == 1
    event = captured[0]
    assert event.path == ["MyCLI", "command4"]
    assert event.params["positional_param1"] == "fixed"
    assert event.params["choice_option"] == "b"
    assert event.extra_args == ["extra"]
    assert event.ctx is ctx
    assert isinstance(result, CliHandlerResult)
    assert result.defpath == "/MyCLI/command4"
    assert result.data == {"ok": True}


def test_dispatcher_argparse_event_and_error_paths():
    resolved = prepare_cli_def()
    captured = []
    dispatcher = CliDispatcher(
        resolved,
        dry_run_handler=lambda event: captured.append(event),
    )

    args = argparse.Namespace(
        _command=resolved.find_by_defpath("/MyCLI/command2"),
        _path="/MyCLI/command2",
        positional_param1=["value"],
        choice_option="a",
    )
    result = dispatcher.dispatch(args, extra_args=["extra"])
    assert result.defpath == "/MyCLI/command2"
    assert result.data is None
    assert captured[0].params["positional_param1"] == "value"
    assert captured[0].extra_args == ["extra"]

    with pytest.raises(RuntimeError, match="No command metadata"):
        dispatcher.dispatch(argparse.Namespace())

    with pytest.raises(RuntimeError, match="Command not found"):
        dispatcher._dispatch("/missing", {})


def test_dispatcher_normalize_result_variants():
    resolved = prepare_cli_def()
    dispatcher = CliDispatcher(resolved)
    command = resolved.find_by_defpath("/MyCLI/command2")
    event = CliEvent(
        path="/MyCLI/command2",
        command=command,
        params={},
    )

    assert dispatcher.normalize_result(None, event).data is None

    existing = CliHandlerResult(defpath="/custom", data="kept")
    assert dispatcher.normalize_result(existing, event) is existing

    converted = dispatcher.normalize_result("value", event)
    assert converted.defpath == "/MyCLI/command2"
    assert converted.data == "value"


@pytest.mark.parametrize("registered", [True, False])
def test_handler_selection_prefers_registry_then_entrypoint(monkeypatch, registered):
    import cli_def.runtime.dispatcher as dispatcher_module

    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"

[cli.greet]
entrypoint = "cli_def.demo.handlers:greet"
args = [{key = "name", type = "str"}]
""")
    assert raw is not None
    selected = []

    def registry_handler(event):
        selected.append("registry")
        return "registered"

    def fallback_handler(event):
        selected.append("fallback")
        return "fallback"

    monkeypatch.setattr(
        dispatcher_module,
        "get_registered_handler",
        lambda path: registry_handler if registered and path == "/Demo/greet" else None,
    )
    runner = CliRunner(raw, fallback_handler=fallback_handler)
    result = runner.run(["greet", "Ada"])

    assert result.exit_code == 0
    assert result.results[0].data == (
        "registered" if registered else "Hello, Ada!"
    )
    assert selected == (["registry"] if registered else [])


def test_dispatcher_fallback_error_result_sets_exit_code(monkeypatch):
    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"

[cli.fail]
""")
    assert raw is not None
    events = []

    def fallback(event):
        events.append(event)
        return CliHandlerResult.make_error(event, "failed")

    result = CliRunner(raw, fallback_handler=fallback).run(["fail"])

    assert len(events) == 1
    assert events[0].path == ["Demo", "fail"]
    assert result.exit_code == 1
    assert result.results[0].kind == CliHandlerResultKind.FAILED
    assert result.results[0].message == "failed"


def test_missing_entrypoint_module_is_reported():
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"

[cli.run]
entrypoint = "cli_def_missing_handler_module:handle"
""")
    assert raw is not None

    with pytest.raises(RuntimeError, match="Failed to load handler"):
        CliRunner(raw)


def test_handler_exception_propagates_from_run(monkeypatch):
    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"

[cli.fail]
""")
    assert raw is not None

    def failing_handler(event):
        raise ValueError("handler failed")

    runner = CliRunner(raw, fallback_handler=failing_handler)
    with pytest.raises(ValueError, match="handler failed"):
        runner.run(["fail"])


@pytest.mark.parametrize("backend", ["argparse", "click"])
def test_pre_dispatch_hook_runs_after_binding_and_can_reject(backend, monkeypatch, caplog):
    if backend == "click":
        pytest.importorskip("click")
    monkeypatch.setattr(logging.getLogger(), "level", logging.getLogger().level)
    raw = CliDefParser().parse_from_toml_text("""
[cli]
key = "Demo"

[cli.run]
args = [
  {key = "target", type = "str"},
  {key = "where", option = "--where", type = "str"},
]
bind = {target = "fixed"}
""")
    assert raw is not None
    calls = []

    def hook(event):
        calls.append(("hook", event))
        if event.params["where"] == "bad":
            raise PreDispatchError("invalid path")

    def handler(event):
        calls.append(("handler", event))
        return CliHandlerResult.make_result(event, data="done")

    runner = CliRunner(raw, fallback_handler=handler, default_backend=backend,
                       pre_dispatch_hook=hook)
    result = runner.run(["run", "--where", "good"])
    assert result.exit_code == 0
    assert result.results[0].data == "done"
    assert [name for name, _ in calls] == ["hook", "handler"]
    assert calls[0][1] is calls[1][1]
    assert calls[0][1].params == {"target": "fixed", "where": "good"}

    calls.clear()
    result = runner.run(["run", "--where", "bad"])
    assert [name for name, _ in calls] == ["hook"]
    assert result.exit_code == 1
    assert result.results[0].kind == CliHandlerResultKind.FAILED
    assert result.results[0].defpath == "/Demo/run"
    assert result.results[0].message == "invalid path"
    assert "/Demo/run: invalid path" in caplog.text


def test_pre_dispatch_hook_applies_to_dry_run_and_unexpected_errors_propagate():
    raw = CliDefParser().parse_from_toml_text('[cli]\nkey = "Demo"\n')
    assert raw is not None
    calls = []

    def hook(event):
        calls.append("hook")
        raise RuntimeError("hook bug")

    runner = CliRunner(raw, dry_run_handler=lambda event: calls.append("handler"),
                       pre_dispatch_hook=hook)
    with pytest.raises(RuntimeError, match="hook bug"):
        runner.run([])
    assert calls == ["hook"]
