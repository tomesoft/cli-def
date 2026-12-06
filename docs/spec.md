
# cli-def TOML Specification v0.1

## 1. Overview

cli-def は TOML により CLI 構造を宣言的に定義する DSL である。

CLI 定義は以下の変換を経て実行される：

```text
TOML → CliDef (AST) → Builder → Runtime → Execution
```

## 2. Root Structure

```toml
[cli]
key = "MyCLI"
help = "Description"
prompt = "mycli> "
```

- `[cli]` は必須
- CLI のルート定義

### 2.1 Fields

|field|type|required|description
|---|---|---|---
|key|str|required|CLI名
|help|str|optional|ヘルプ
|prompt|str|optional|repl実行時のプロンプト文字列

## 3. Command Definition

```toml
[cli.command]
help = "Description"
args = [...]
entrypoint = "module:function"
```

- Command Definitionにおいては `[cli.<command>]`の`<command>`部分が key として扱われる
- `[cli.<command>.<subcommand>]` のようにサブコマンドも定義可能

### 3.1 Fields

|field|type|required|description
|---|---|---|---
|help|str|optional|ヘルプ
|args|list|optional|引数定義
|entrypoint|str|optional|実行関数
|inherit_from|list[str]|optional|継承元
|bind|table|optional|パラメータ固定
|visibility|str|optional|`public`（既定）または `hidden`
|add_help|bool|optional|argparse and native: enable or disable automatic `-h` / `--help`

`visibility = "hidden"` のコマンドは通常どおり解析・実行できるが、ヘルプの
コマンド一覧および補完候補には表示されない。ヘルプ用のツリー表示では、
非表示コマンド配下の定義も除外される。完全なASTダンプには非表示コマンドも含まれる。

```toml
[cli.cat-file]
visibility = "hidden"
entrypoint = "myapp.git:cat_file"
```

### 3.2 Forwarding Help to Another CLI

For a command whose handler forwards unrecognized arguments to another CLI,
set `add_help = false` on that command:

```toml
[cli.plugin]
help = "Execute plugin commands"
add_help = false
entrypoint = "myapp.plugins:dispatch"
```

The argparse and native backends then leave `-h` and `--help` in the unrecognized arguments
instead of printing the forwarding command's help and exiting. The handler can
pass these arguments to the downstream CLI through `event.extra_args`.

When omitted, existing defaults are preserved: subcommands have automatic help,
while commands built as standalone parsers have automatic help only when their
`help` field is set. This setting does not affect the Click backend.

## 4. Argument Definition

```toml
args = [
  {key="name", mult="?", type="str"},
  {key="upper", option="--upper", aliases=["-U"], is_flag=true, default=false},
  {key="plan", option="--plan", choices=["A", "B", "C"], default="A"},
  {key="path", spec_type="path"},
]
```

### 4.1 Fields

|field|type|required|description
|---|---|---|---
|key|str|required|パラメータ名
|mult|str|optional|"1", "?", "*" 省略時のデフォルトについては後述
|type|str|optional|str, int など
|option|str|optional|CLIオプション (指定がない場合には positional argument として扱う)
|aliases|list[str]|optional|オプションの別名(典型的にはshort version)
|is_flag|bool|optional|trueならフラグ(*1)
|action|str|optional|`append` で値を取るオプションの繰り返し指定を許可
|choices|list[Any]|optional|選択肢リスト
|default|Any|optional|デフォルト値
|spec_type|str|optional|値の仕様型(例: "path", "port", "integer")
|help|str|optional|ヘルプ

For a repeatable option that takes one value per occurrence, use
`mult = "1"` with `action = "append"`. Argparse returns a list, while Click
returns a tuple. Without a default, omission yields `None` and an empty tuple,
respectively.
With `mult = "*"`, the backends differ in how many values each occurrence
consumes; prefer `mult = "1"` for portable definitions.

For value-taking options, `action = "append"` cannot be combined with
`mult = "1..*"` (including its equivalent `mult = "+"`).
Normal resolution raises `ValueError` for this combination; `cli-def validate`
reports it as `E_ARG_COMBINATION_ERROR` and exits with an error.

### 4.1.1 spec_type Field

The `spec_type` field enables specification-based validation and transformation of argument values.
This allows user applications to define custom validation rules beyond basic type checking.

Regex specifications can be declared at the top level and referenced by name:

```toml
[spec_types.identifier]
regex_pattern = '[a-zA-Z][a-zA-Z0-9]*'

[cli]
key = "MyApp"
args = [{key = "name", spec_type = "identifier"}]
```

Patterns use Python regular expressions and must match the entire string
(`re.fullmatch`). Invalid patterns or specification fields fail when the TOML
is loaded. A missing optional value is skipped and each element of a
multiple-value argument is checked independently. Values are not transformed.
For `action = "append"`, TOML specifications check every value in every
occurrence.
Spec types from included files are merged by name; duplicate names are errors.

An alias can refer to another declared TOML spec type, including one from an
include:

```toml
[spec_types.my_identifier]
extends = "identifier"
```

The alias inherits all validation and argument choice behavior, but keeps its
own name on the resolved argument, so an application hook can add checks for
`my_identifier`. Alias chains are supported. `extends` cannot be combined
with other fields; an unknown target or a cycle is an error at resolution.
Registry-only types cannot be alias targets. The raw definition retains
`extends`; the resolved definition exposes the inherited fields instead.
A custom pre-dispatch hook replaces the standard hook, so call
`default_pre_dispatch_hook(event, mode="strict")` first if both are needed.

Alternatively, a specification may declare a non-empty list of string choices:

```toml
[spec_types.color]
choices = ["red", "green", "blue"]

[cli]
key = "MyApp"
args = [{key = "color", option = "--color", spec_type = "color", choices = ["red", "green"]}]
```

`choices` and `regex_pattern` are mutually exclusive. The type's choices are
inherited by arguments; argument choices may narrow the list but must be a
subset. Flags cannot use string-valued specification choices. Both backends
check explicit CLI values against the resulting argument choices, including
when the pre-dispatch hook is disabled. The standard hook also checks present
default and bound values and checks each element of a multiple-value argument.

For integer choices, set `base_type` to `"num"`:

```toml
[spec_types.one_to_three]
base_type = "num"
choices = [1, 2, 3]
```

The choices must be integers, not booleans or floats. CLI text is compared
using Python's `int()` and remains unchanged when passed to the handler. For
example, `01` and `+1` match `1`, while `1.0` does not. Integer default and
bound values are also supported. Argument choices must be an integer subset.
Floating-point choices are not yet supported.

An integer range can be declared instead:

```toml
[spec_types.port_number]
base_type = "num"
min = 1
max = 65535
```

`min` and `max` are inclusive integers; either may be omitted, but at least one
is required. `min` must not exceed `max`. Ranges are mutually exclusive with
specification-level `choices` and `regex_pattern`, and cannot be used with
flags. Values are interpreted with `int()` only for validation; the original
values are retained. The standard pre-dispatch hook checks the range, so
disabling it disables range validation. An argument's own `choices` remain
subject to the usual backend checks. Floating-point ranges are not supported.

Existing paths can be checked with `base_type = "posix_path"`:

```toml
[spec_types.existing_file_path]
base_type = "posix_path"
exists = true
kind = "file"
suffixes = [".toml"]

[cli]
key = "MyApp"
args = [{key = "input", option = "--input", spec_type = "existing_file_path"}]
```

`kind` may be `"file"` or `"directory"`; when omitted, either a regular file
or a directory is accepted. Symbolic links are followed, and relative paths
are resolved against the process working directory, not the TOML location.
For `kind = "file"`, `suffixes` may list case-sensitive trailing suffixes such
as `[".toml", ".tml"]`. The suffixes are enforced by validation and by REPL
file completion; directories remain available in completion for navigation.
The standard pre-dispatch hook checks the path, retaining the original value;
disabling it disables this check. Omitted optional values are skipped and
multiple values are checked individually. `exists = false`, flags, special
files and combinations with `regex_pattern`, `choices` or `min`/`max` are not
supported. A successful check does not guarantee the path remains available
or that the application can open it later.

Parsed and resolved definitions are available as `SpecTypeDef` objects through
`cli_def.spec_types`. Resolved definitions expose their validators
separately through `resolved_cli_def.spec_type_validators`. `SpecTypeDef` has an
optional `base_type` field, defaulting to `"any"`, reserved for future use; it
does not convert values. TOML currently accepts `"num"` and `"posix_path"`; with
a regex the base type is metadata only. Numeric choices and ranges enable
integer comparison, and `exists = true` enables path validation. Other
`base_type` values remain programmatic metadata.
An argument's `spec_type` property is a `SpecTypeDef` or `None`. Arguments
accept a name or a name-only `SpecTypeDef` as input; definitions with validation
fields must instead be declared in `cli_def.spec_types`. Resolution replaces
name-only references with matching declared definitions. References without a
declaration retain their name and are looked up in the registry at validation
time.

The package also provides a TOML resource:

```toml
[cli]
key = "MyApp"
include = ["builtin:spec_types.toml"]
```

It declares `ascii_identifier` (an ASCII letter followed by ASCII letters or
digits), `slug` (lowercase alphanumeric segments separated by single hyphens),
`uuid` (a UUID-shaped string, without version or variant checks), `hex` (one
or more hexadecimal characters), and `posix_path`. `posix_path` only rejects
empty strings and NUL characters: Unicode, whitespace, newlines and backslashes
are accepted. It does not check filesystem existence, access rights, path
length, encoding, or platform-specific restrictions. The built-in include can
be combined with filesystem includes, and works with TOML loaded from text.
Unknown `builtin:` includes and duplicate specification names are errors.

Built-in spec types (provided by cli-def, registered explicitly with
`register_builtin_spec_types`):
- `path`: File or directory path validation
- `integer`: Integer value validation
- `port`: Network port number validation (1-65535)

Custom spec types can be registered at runtime:

```python
from cli_def.core.models import get_spec_type_registry, SpecType

class CustomSpec:
    def validate(self, value):
        # Validate and optionally transform the value
        if not is_valid(value):
            raise ValueError(f"Invalid: {value}")
        return transform(value)
    
    def describe(self):
        return "Custom validation spec"

registry = get_spec_type_registry()
registry.register("custom", CustomSpec())
```

`CliRunner`, `CliSession`, and `CliDispatcher` validate before dispatch using
the standard hook by default. In `spec_type_mode="permissive"` (the default),
unknown spec types are skipped with a warning; in `"strict"` they are errors.
Both modes reject invalid values of known spec types. Omitted optional values
are skipped. A TOML definition with the same name as a registered type is an
error when validation runs, and registering a name twice is also an error.

A custom `pre_dispatch_hook` replaces the standard hook; pass
`empty_pre_dispatch_hook` to disable it. `spec_type_mode` controls only the
standard hook selected automatically, not a custom hook. When calling
`validate_argument_spec_types` directly, its `mode` defaults to `"strict"`.
Registered validators receive each present parameter value as a whole; the
per-element rule above applies to TOML specifications.
`transform_argument_values` supports registered types, not TOML regex
specifications.

Validation is performed in the CLI handler using runtime support functions:

```python
from cli_def.runtime import validate_argument_spec_types, transform_argument_values

@cli_def_handler
def my_handler(event: CliEvent):
    # Option 1: Validate without transformation
    errors = validate_argument_spec_types(event)
    if errors:
        # Handle validation errors
        for param_key, error_msg in errors.items():
            print(f"Error in {param_key}: {error_msg}")
    
    # Option 2: Transform values (may raise ValueError on invalid input)
    transformed_params = transform_argument_values(event)
    # transformed_params now contains validated/transformed values
```
(*1) If is_flag is true:

- type is implicitly bool
- mult must be "1"

### 4.2 mult

mult 指定省略時は、以下のルールで決定する

- positional argument の場合 `1..1`
- optional argument の場合 `0..1`

If mult is not specified, it is inferred as follows:

- Positional arguments:
    mult = "1..1"

- Optional arguments (option is specified):
    mult = "0..1"

The presence of a default value does not affect multiplicity.

A future extension may allow explicit required specification.

## 5. Inheritance

```toml
[cli.child]
inherit_from = ["parent"]
```

### 5.1 Rules

- (keyが一致する *1)親の定義を継承する
- child が指定したフィールドは上書きされる
- 複数継承は順序適用（後勝ち）

(*1) inherit_from refers to command keys within the same CLI namespace.  
Each entry must refer to an existing command key.  
Resolution is based on defpath

Only leaf commands (commands without subcommands) can be used as inheritance sources.

Commands that define subcommands are considered containers and cannot be inherited from.

Attempting to inherit from a non-leaf command results in an error.


### 5.2 Inheritance Order

When multiple inheritance sources are specified:

    inherit_from = ["A", "B", "C"]

The resolution order is:

    A → B → C → child

Later entries override earlier ones.

### 5.3 Inheritance Level

Inheritance is resolved only one level deep.

Transitive inheritance is not applied.

### 5.4 Inheritance semantics

inherit_from semantics:

- Not specified: no inheritance
- ["*"]&#58; inherit all templates in same level
- ["name"]&#58; inherit specific templates
- Paths support relative/absolute

inherit_from supports:

- absolute path (/...)
- relative path (./, ../)
- local name (same level)

## 6. Parameter Binding（Partial Application）

```toml
[cli.greet-john]
inherit_from = ["greet"]
bind = {name = "John"}
```

### 6.1 Fields

|field|type|required|description
|---|---|---|---
|bind|table[str, Any]|optional|値バインド辞書

### 6.2 Semantics

- `bind` はコマンドのパラメータを固定する
- 実行時のパラメータとマージされる

### 6.3 Merge Rule

```python
final_params = merge(runtime_params, bound_params)
```

final_params is constructed as follows:

1. Start from runtime_params
2. For each key in bound_params:
   - override runtime_params[key] with bound_params[key]
3. Result is final_params

### 6.4 Override Policy

デフォルト：bind が優先（override不可）

### 6.5 Type Rules

|mult|bind value
|---|---
|"1"|scalar
|"?"|scalar or null
|"*"|list

### 6.6 Inheritance with bind

```toml
parent.bind + child.bind → child優先でマージ
```

- bind keys must correspond to defined arguments
- bind values must satisfy argument type constraints
- bind values must satisfy mult constraints

## 7. Entrypoint Resolution

```toml
entrypoint = "module:function"
```

### 7.1 Rules

- 指定されていればそれを使用
- 未指定の場合、親から継承
- If no entrypoint is resolved after inheritance, the command is handled by fallback handler

## 8. defpath

構造上の各ノードの`key`を`/`で連結したものを `defpath` (definition path) とする  
 `/MyCLI/command/arg` のように表現し、定義上のノードを一意に指し示すことができる

defpath is used as a unique identifier for commands and is used for:

- handler binding
- command resolution
- runtime dispatch

## 9. Resolution Model

cli-def defines two representations:

- Raw definition: as written in TOML
- Resolved definition: fully expanded, used for execution

Runtime and builders operate only on resolved definitions.

## 10. Execution Model

CLI実行時：

1. Parse CLI arguments into runtime_params
2. Resolve command definition (including inheritance)
3. Apply parameter binding to produce final_params
4. Construct CliEvent
5. Dispatch event to handler

## 11. REPL

```bash
cli-def repl
```

- コマンドを逐次実行
- 結果は内部ストアに保存

## 12. Reserved Commands

- `_` で始まるコマンドは内部用途、command template(あるいはargumentグループ)として `inherit_from=["_template"]` から参照可能

## 13. Resolution Phase

CLI definitions are transformed into a resolved form before execution.

This process includes:

- inheritance resolution
- argument merging
- parameter binding merge
- entrypoint resolution

### 13.1 Raw vs Resolved

Raw definition:
  - preserves user input

Resolved definition:
  - fully expanded
  - used for execution


## 14. Include

The `include` field may be specified in the `[cli]` section.

Example:

```toml
    [cli]
    include = ["file1.toml", "file2.toml"]
```

Included files must also define a `[cli]` section.

Inclusion is processed in order, and later definitions override earlier ones.

The `include` field is not present in resolved definitions.


## 15. Early Parse

`_early` commands are evaluated before normal parsing.
They are not part of the resolved CLI tree.

Early parsing uses the native parser regardless of the selected backend.
Options and aliases must match exactly: abbreviated long options and combined
short flags are left unrecognized. Unrecognized tokens retain their order.
The `--` delimiter and all following tokens are left untouched for normal
parsing. When they are not defined as early options, `-h` and `--help` before
`--` are also left in place for normal help handling or forwarding; their presence is recorded in
`event.ctx.help_requested`. Help tokens after `--` do not set this flag.

Early arguments support `store`, `append`, and boolean flag actions
`store_true` and `store_false`. Unsupported actions are reported as errors.
Invalid choices, including a missing value for the built-in `--backend`, exit
with status 2 before dispatch.