
# Changelog

[日本語](CHANGELOG.ja.md)

All notable changes to this project will be documented in this file.

## [0.2.2] - 2026-12-01

### Changed

- Reject `action = "append"` with `mult = "1..*"` for value-taking options;
  `validate` reports `E_ARG_COMBINATION_ERROR`
- Return a nonzero exit code when `validate` reports errors

### Fixed

- Preserve repeatable option values through argparse and dispatch; support
  repeatable options in the Click backend

---

## [0.2.1] - 2026-11-27

### Added

- Added project initialization and CLI test generation and execution commands
- Added Japanese documentation

### Changed

- Set the minimum supported Python version to 3.12

### Fixed

- Fixed transitive inheritance through included concrete commands
- Fixed Click dispatch for root commands
- Fixed forwarding help to downstream CLIs with argparse
- Included the project template TOML in built distributions

---

## [0.2.0] - 2026-04-19

### Added

- Introduced Resolved model layer
- Added parameter binding (`bind`)
- Added `validate` command

### Changed

- Improved inheritance behavior (`inherit_from`)
- Added support for relative paths (`../`)
- Improved help and dump output

### Fixed

- Fixed click backend handling for variadic positional arguments

---

## [0.1.1] - 2026-04-08

### Changed

- Documents and Ux of scripts update

---

## [0.1.0] - 2026-03-22

### Added

- Initial release