
# Changelog

[日本語](CHANGELOG.ja.md)

All notable changes to this project will be documented in this file.

## [0.4.0] - 2026-12-03

### Added

- Added layered REPL help with command summaries and command-specific options
- Added ANSI-colored prompts and `prompt_toolkit`-based Tab completion
- Added command, option, subcommand, alias, choice, and path completion
- Added `spec_type` suffix filters for existing file paths
- Added application-defined specification type completion providers
- Added `cli-def --version` and `cli-def -V`

### Changed

- Repeated options are omitted from completion after use, except repeatable
  `action = "append"` options
- REPL path completion honors `kind` and `suffixes` metadata

---

## [0.3.1] - 2026-12-01

### Changed

- Reject `action = "append"` with `mult = "1..*"` for value-taking options;
  `validate` reports `E_ARG_COMBINATION_ERROR`
- Return a nonzero exit code when `validate` reports errors

### Fixed

- Preserve repeatable option values through argparse and dispatch; support
  repeatable options in the Click backend
- Validate each value of repeatable options against TOML specification types

---

## [0.3.0] - 2026-11-28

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