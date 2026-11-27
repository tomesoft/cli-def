from cli_def.runtime.scanner import (
    CliHandlerScanner,
    CliHandlerScannerResult,
)


def test_scanner_result_digest():
    digest = {
        "scan_coverage": {"pkg": True},
        "catalog_digest": {"pkg": [{"path": "/Demo"}]},
    }
    result = CliHandlerScannerResult.from_digest(digest)

    assert result.catalog is None
    assert result.to_digest() == digest


def test_scanner_import_modules_and_missing_package():
    scanner = CliHandlerScanner()

    assert scanner.can_import("cli_def")
    assert not scanner.can_import("definitely_missing_cli_def_package")
    assert scanner.scan("definitely_missing_cli_def_package", no_subprocess=True, recursive=True) is None

    coverage = scanner.import_modules("cli_def", recursive=False)
    assert coverage["cli_def"] is True
    assert coverage
