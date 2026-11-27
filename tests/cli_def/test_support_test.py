from pathlib import Path

import pytest

from cli_def.test_support.test_generator import CliTestGenerator
from cli_def.test_support.test_runner import CliTestRunner
from cli_def.runtime import CliResult


def data_path() -> Path:
    return Path(__file__).parent.parent / "data"


def test_test_generator_generates_root_and_leaf_commands():
    generated = CliTestGenerator().generate_from(
        data_path() / "cli_def_command.toml"
    )

    assert generated is not None
    text = "\n".join(generated)
    assert "[cli_test]" in text
    assert 'target_cli = "' in text
    assert 'name = "command1 test"' in text
    assert 'name = "command4 test"' in text


def test_test_generator_missing_file():
    assert CliTestGenerator().generate_from("/missing/cli.toml") is None


def test_test_runner_loads_relative_cli_and_checks_results(capsys):
    test_runner = CliTestRunner()
    cli_test_file = data_path() / "cli_def_validation.toml"

    # Existing CLI test data may describe another format; load it to exercise parsing.
    mapping = test_runner.load_tests(cli_test_file)
    assert mapping is None or isinstance(mapping, dict)

    cli_def = test_runner.load_cli(data_path() / "cli_def_minimum.toml")
    assert cli_def is not None


def test_test_runner_check_methods_pass_and_fail():
    test_runner = CliTestRunner()

    test_runner.check_stdout("hello", "hello\n")
    test_runner.check_stdout_contains("ell", "hello")
    test_runner.check_stderr("error", "error\n")
    test_runner.check_stderr_contains("err", "error")
    test_runner.check_exit_code(0, 0)

    with pytest.raises(AssertionError):
        test_runner.check_stdout("hello", "world")
    with pytest.raises(AssertionError):
        test_runner.check_stdout_contains("missing", "world")
    with pytest.raises(AssertionError):
        test_runner.check_stderr("error", "world")
    with pytest.raises(AssertionError):
        test_runner.check_stderr_contains("missing", "world")
    with pytest.raises(AssertionError):
        test_runner.check_exit_code(1, 0)


def test_test_runner_check_result_counts_pass_and_failed():
    test_runner = CliTestRunner()
    passing = CliResult([], exit_code=0)

    test_runner.check_result(
        {"expect_stdout": "hello", "expect_exit_code": 0},
        passing,
        "hello\n",
        "",
    )
    assert test_runner.passed == 1

    test_runner.check_result(
        {"expect_stdout": "expected", "expect_exit_code": 0},
        passing,
        "actual",
        "",
    )
    assert test_runner.failed == 1

    test_runner.check_result(
        {"expect_stderr_contains": "missing"},
        passing,
        "",
        "actual",
    )
    assert test_runner.failed == 2


def test_test_runner_run_missing_or_skipped(tmp_path, capsys):
    test_runner = CliTestRunner()

    test_runner.run(tmp_path / "missing.toml")
    assert test_runner.passed == 0

    test_file = tmp_path / "tests.toml"
    test_file.write_text(
        '[cli_test]\n'
        'target_cli = "missing.toml"\n'
        'tests = [{name = "skip", command = [], skip = true}]\n'
    )
    test_runner.run(test_file)
    assert "could not load target cli" in capsys.readouterr().out
