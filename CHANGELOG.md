
# Changelog

[日本語](CHANGELOG.ja.md)

All notable changes to this project will be documented in this file.

## [0.3.0] - Unreleased

### Added

- Added `spec_type` references to argument definitions and reusable TOML
  specification types with regex, choices, integer ranges, path existence
  checks, and aliases
- Added built-in TOML specification types and a registry for custom validators
- Added pre-dispatch hooks with strict and permissive specification validation

### Changed

- The default pre-dispatch hook validates known specification types; unknown
  types are warned and skipped by default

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