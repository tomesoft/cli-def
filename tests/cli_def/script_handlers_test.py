from pathlib import Path

from cli_def.core.parser import CliDefParser
from cli_def.core.resolver import CliDefResolver
from cli_def.runtime import CliEvent, CliRuntimeContext
from cli_def.script.handlers.search import run_search
from cli_def.script.handlers.run import run_run
from cli_def.script.handlers.repl import run_repl
from cli_def.demo.handlers import echo, greet, build, test as demo_test, deploy
from cli_def.script.handlers.scan import pretty_report as scan_pretty_report, run_scan
from cli_def.script.handlers.validate import run_validate
from cli_def.script.handlers.init import run_init
from cli_def.script.handlers.test import generate_test, run_test
from cli_def.script.main import main


def data_path() -> Path:
    return Path(__file__).parent.parent / "data"


def make_event(defpath: str, params: dict, extra_args=None, ctx=None):
    raw = CliDefParser().parse_from_toml(data_path() / "cli_def_minimum.toml")
    resolved = CliDefResolver().resolve(raw)
    command = resolved.find_by_defpath(defpath) or resolved
    return CliEvent(
        path=defpath,
        command=command,
        params=params,
        extra_args=extra_args,
        ctx=ctx or CliRuntimeContext(),
    )


def test_search_missing_directory_and_empty_directory(tmp_path, capsys):
    missing = tmp_path / "missing"
    event = make_event("/MinimumCLI", {"directory_to_search": str(missing)})
    result = run_search(event)

    assert "directory not found" in result.message
    assert "[Error]" in capsys.readouterr().out

    event.params = {
        "directory_to_search": str(tmp_path),
        "recursive": False,
        "dump_all": False,
    }
    result = run_search(event)
    assert result.data == {}


def test_run_run_missing_cli():
    event = make_event(
        "/MinimumCLI",
        {"cli_def_file": "/missing/cli.toml"},
        ctx=CliRuntimeContext(),
    )
    result = run_run(event)

    assert result.message is not None
    assert "could not load" in result.message


def test_run_repl_missing_cli():
    event = make_event(
        "/MinimumCLI",
        {"cli_def_file": "/missing/cli.toml"},
        ctx=CliRuntimeContext(),
    )
    result = run_repl(event)

    assert result.message is not None
    assert "could not load" in result.message


def test_demo_handlers():
    echo_event = make_event("/MinimumCLI", {"message": ["hello", "world"]})
    echo_result = echo(echo_event)
    assert echo_result.data == "hello world"

    greet_event = make_event(
        "/MinimumCLI",
        {"name": "Ada", "upper": True},
    )
    assert greet(greet_event).data == "HELLO, ADA!"

    assert greet(make_event("/MinimumCLI", {})).data == "Hello, world!"

    build_event = make_event(
        "/MinimumCLI",
        {"target": "app", "verbose": True},
    )
    assert build(build_event).data == "[build] target=app verbose=True"

    test_event = make_event(
        "/MinimumCLI",
        {"pattern": "unit", "verbose": False},
    )
    assert demo_test(test_event).data == "[test] pattern=unit verbose=False"

    deploy_event = make_event(
        "/MinimumCLI",
        {"env": "prod", "force": True},
    )
    assert deploy(deploy_event).data == "[deploy] env=prod force=True"


def test_scan_pretty_report_and_missing_package(monkeypatch, capsys):
    event = make_event(
        "/MinimumCLI",
        {"show_early": True},
        ctx=CliRuntimeContext(verbose=True),
    )
    digest = {
        "scan_coverage": {"pkg": True},
        "catalog_digest": {
            "/Demo": [{
                "entrypoint": "demo.handlers:echo",
                "description": "Echo",
                "late_binding": True,
            }]
        },
    }
    scan_pretty_report(event, digest, {"demo.handlers:echo"})
    assert "Echo" in capsys.readouterr().out

    class MissingScanner:
        def scan(self, *args, **kwargs):
            return None

    monkeypatch.setattr(
        "cli_def.script.handlers.scan.CliHandlerScanner",
        MissingScanner,
    )
    event.params = {"package": "missing_package"}
    result = run_scan(event)
    assert "package_name not found" in result.message


def test_validate_missing_and_valid_cli(tmp_path):
    missing_event = make_event(
        "/MinimumCLI",
        {"cli_def_file": str(tmp_path / "missing.toml")},
    )
    missing = run_validate(missing_event)
    assert "could not load" in missing.message

    valid_event = make_event(
        "/MinimumCLI",
        {"cli_def_file": str(data_path() / "cli_def_simple.toml")},
    )
    valid = run_validate(valid_event)
    assert valid.message == "No error found"


def test_validate_command_reports_invalid_append_combination(tmp_path, capsys):
    path = tmp_path / "invalid.toml"
    path.write_text("""
[cli]
key = "tool"
[cli.run]
args = [{key = "exclude", option = "--exclude", mult = "+", action = "append"}]
""")

    assert main(["validate", str(path)]) == 1
    output = capsys.readouterr()
    assert "E_ARG_COMBINATION_ERROR" in output.out
    assert "/tool/run/exclude" in output.out
    assert "action='append' cannot be combined with mult='1..*'" in output.out
    assert "Traceback" not in output.err


def test_validate_command_fails_for_existing_validation_errors(capsys):
    assert main(["validate", str(data_path() / "cli_def_validation.toml")]) == 1
    assert "E_ARG_MULT_ERROR" in capsys.readouterr().out


def test_init_existing_and_new_project(tmp_path):
    existing_event = make_event(
        "/MinimumCLI",
        {"new_project": str(tmp_path)},
    )
    existing = run_init(existing_event)
    assert "already exists" in existing.message

    new_path = tmp_path / "new-project"
    new_event = make_event(
        "/MinimumCLI",
        {"new_project": str(new_path)},
    )
    created = run_init(new_event)
    assert created.data is None
    assert (new_path / "cli_def.toml").exists()


def test_generate_and_run_test_handlers(tmp_path):
    generate_event = make_event(
        "/MinimumCLI",
        {
            "cli_def_file": str(data_path() / "cli_def_simple.toml"),
            "with_output": True,
        },
    )
    generated = generate_test(generate_event)
    assert generated.data

    missing_event = make_event(
        "/MinimumCLI",
        {"cli_def_file": "/missing/cli.toml"},
    )
    missing = generate_test(missing_event)
    assert "Could not load" in missing.message

    run_event = make_event(
        "/MinimumCLI",
        {"cli_test_file": str(tmp_path / "missing.toml")},
    )
    assert run_test(run_event) is None
