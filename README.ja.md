# cli-def

[English](README.md)

argparse / click バックエンド向けの統一されたランタイムと REPL を備えた、CLI 構造を定義するための宣言的 DSL です。

プロジェクトページ:
https://cli-def.tomesoft.net

ソースコード:
https://github.com/tomesoft/cli-def

## 0.4.0 の新機能

- 段階的なコマンドヘルプとANSIカラー付きREPLプロンプト
- コマンド・オプション・別名・サブコマンド・パスのTab補完
- ファイル拡張子フィルタと `spec_type` 向けアプリケーション定義の補完provider
- `cli-def --version` / `cli-def -V`

## 0.2.0 の新機能

- Resolved モデル層を導入
- パラメータのバインド（`bind`）を追加
- `validate` コマンドを追加
- 継承（`inherit_from`）を改善
- 相対パス（`../`）のサポートを追加
- ヘルプとダンプの出力を改善
- `_early` 解析フェーズを導入

## ✨ 機能

- CLI 構造を宣言的に定義（TOML / Python モデル）
- 以下の CLI 実装を生成:
  - `argparse`（標準ライブラリ、追加依存なし）
  - `click`（オプションの依存パッケージ）
- 以下を分離:
  - CLI 定義（DSL）
  - ランタイム実装（ビルダー）
- 組み込みランタイム:
  - イベントモデル（`CliEvent`）
  - Runner
  - Dispatcher
  - エントリポイントの解決（`module:function`）
  - 結果の伝播
  - **仕様型（spec_type）バリデーション**
- 対話型 REPL をサポート
- CLI チェーン（一つの CLI から別の CLI を実行）

## 📦 インストール

Python 3.12 以降が必要です。

コア（argparse のみ）

```bash
pip install cli-def
```

click サポート付き

```bash
pip install cli-def[click]
```

## 🚀 簡単な例

```toml
[cli]
key = "Your CLI"
help = "Help of your CLI"
prompt = "yourcli> "

[cli.echo]
args = [{key="message", mult="+"}]
```

```bash
cli-def run example.toml -- echo hello world

[run] forwarding args: ['echo', 'hello', 'world'], no_ctx_propagate: False
=== fallback handler ===
  PATH: ['Your CLI', 'echo']
  PARAMS: {'message': ['hello', 'world']}
```

## コマンド定義のスケッチ

実際のコマンドライン例から、TOML 定義のたたき台を生成できます。

```bash
cli-def sketch -- myapp deploy artifact.tar --env prod --force
```

```toml
[cli]
key = "myapp"

[cli.deploy]
args = [
  {key="arg1", mult=1, type="str"},
  {key="env", option="--env", mult=1, type="str"},
  {key="force", option="--force", is_flag=true, default=false}
]
```

スケッチ機能は入力例を実行しません。先頭トークンを CLI 名、続く
オプションではないトークンをコマンド名として扱います。オプションの次が
オプションではないトークンなら値、それ以外はフラグと推測します。
繰り返し指定された値オプションには `action = "append"` を使います。
生成された引数名と型は利用前に確認してください。

値を波括弧で書くと `choices` に変換されます。

```bash
cli-def sketch -- myapp show --level '{high,mid,low}'
```

```toml
{key="level", option="--level", mult=1, type="str", choices=["high", "mid", "low"]}
```

シェルによる波括弧展開を避けるため、値を引用符で囲んでください。
候補がすべて整数の場合は、整数の `choices` を生成します。

角括弧で囲むと任意引数を表現できます。

```text
sketch> tool show [--level {1,2,3}]
{key="level", option="--level", mult="?", type="int", choices=[1, 2, 3]}
```

大文字識別子は位置引数のプレースホルダーとして扱われます。

```text
sketch> tool copy FILE...
{key="file", mult="+", type="str"}
```

多重度は `FILE?`、`FILE*`、`FILE+`、`FILE...` の接尾辞で指定でき、
`...` は `+` と同じ意味です。`--output PATH` や `--tag TAG*` のように
オプション値の指定にも利用できます。

`cli-def sketch --help` でスケッチコマンドのヘルプを表示できます。
サンプルコマンド自体に `--help` を含める場合は `--` 区切りの後ろに
記述してください。

連続してスケッチする場合は、`--interactive` または `-I` で対話モードを
開始できます。

```text
$ cli-def sketch -I
sketch> myapp deploy artifact.tar --env prod --force
[cli]
key = "myapp"
...
sketch> myapp status --json
...
sketch> exit
```

各行をパース、TOML への翻訳、検証してから表示します。空行は無視し、
`exit`、`quit`、または EOF で終了します。

## 🚀 クイックスタート（デモ）

```bash
cli-def demo beginner
```

beginner プロファイルは beginner.toml を読み込みます（詳細は GitHub リポジトリを参照してください）。

```text
Type ':help' to list commands, ':exit' to exit
demo[beginner]> echo a b c d
a b c d

-> out[0]
demo[beginner]> greet John --upper
HELLO, JOHN!

-> out[1]
```

advanced デモ:

```bash
cli-def demo advanced
```

プロファイル:
https://github.com/tomesoft/cli-def/tree/main/src/cli_def/demo/profiles

## backend 非依存パーサー（試作）

`native` を指定すると、argparse や click を使わず、解決済みの CLI 定義と
入力トークン列からハンドラーイベントを構築します。

```python
runner = CliRunner(cli_def, default_backend="native")
result = runner.run(["run", "--name", "Ada"])
```

CLI からも指定できます。選択は `run` や `repl` の対象にも引き継がれます
（`--no-ctx-propagate` を指定した場合を除く）。CLI 自体の早期オプション解析には、
選択された backend にかかわらず native パーサーを使用します。

```bash
cli-def --backend native run example.toml
cli-def --backend native repl --file example.toml
```

native backend の `--help` は、選択したコマンドにサブコマンドがあればその一覧を、
なければそのコマンドの引数を解決済みヘルプ表で表示します。
ルートヘルプには有効な早期オプションも表示されます。
末端のヘルプには ANSI 色付きの `usage:` 行が付き、
`CliDefDumper.format_usage(resolved_command)` でプレーンテキストを、
`color=True` で色付きの文字列を生成できます。
REPL の `:help <command>` は現在も argparse を使用します。
`CliArgumentParser` の解析結果 `result.params` と早期解析後の値には
`ParamsView` を使用します。キー・属性の両方で参照できますが、キーの追加・変更は
できません。元の mapping のキーと値の対応はコピーされますが、値自体はコピーされません。
`get`、`items` など既存属性と同名のキーは `params["items"]` のように参照します。
既存のハンドラーに渡す `event.params` は従来どおり `dict` です。
現在の試作では、コマンド／サブコマンド、別名、option、positional argument、
`mult`、`action = "append"`、default、bind、choices、未認識引数の転送を扱います。
構文エラー時はハンドラーを実行せず終了コード `2` を返します。
これは移植用コアの検証段階であり、既存の argparse / click backend はそのまま利用できます。

## ディスパッチ前フック

正規化済みのイベントをハンドラー実行前に確認するフックを一つ指定できます。
argparse と click のどちらでも利用できます。

```python
from cli_def.runtime import CliRunner, PreDispatchError

def check_event(event):
    if event.params.get("where") == "invalid":
        raise PreDispatchError("Invalid path")

runner = CliRunner(cli_def, pre_dispatch_hook=check_event)
result = runner.run(["search", "--where", "invalid"])
```

イベントは読み取り専用として扱ってください。フックは dry-run ハンドラーの前にも
実行されます。`PreDispatchError` はログに記録され、ハンドラーを呼ばずに失敗の
`CliHandlerResult` と終了コード 1 を返します。それ以外の例外は伝播します。
省略または `None` の場合、標準フックが `spec_type` を検証します。
標準フック以外を指定すると標準フックは置き換えられます。
`CliSession` でもフックとモードを指定でき、reload 後も維持されます。

```python
from cli_def.core.models import get_spec_type_registry, register_builtin_spec_types
from cli_def.runtime import CliRunner, empty_pre_dispatch_hook

register_builtin_spec_types(get_spec_type_registry())
runner = CliRunner(cli_def)                          # permissive
runner = CliRunner(cli_def, spec_type_mode="strict")
runner = CliRunner(cli_def, pre_dispatch_hook=empty_pre_dispatch_hook)
```

`permissive`（デフォルト）は未登録の仕様型を警告して通過させます。
`strict` は未登録をエラーにします。両モードとも登録済み・TOML 定義済みの
仕様型で検証に失敗した場合はエラーです。ビルトイン型の登録は自動ではありません。
`spec_type_mode` は標準フックに適用され、カスタムフックには適用されません。

仕様型はレジストリに登録するか、TOML で定義できます。
組み込みの TOML 定義を読み込む場合は、次のように指定します。

```toml
[cli]
key = "MyApp"
include = ["builtin:spec_types.toml"]

[cli.search]
args = [{key = "where", option = "--where", spec_type = "posix_path"}]
```

組み込み型は `ascii_identifier`（英字で始まる英数字）、`slug`（小文字英数字と
区切りハイフン）、`uuid`（UUID の表記形式）、`hex`（16進文字列）、
`posix_path`（空文字と NUL を除くパス文字列）です。`posix_path` は Unicode、
空白、改行、バックスラッシュも許容します。存在・アクセス権・長さ・エンコーディング
など、実際のファイルシステムで使用可能かどうかは確認しません。
組み込み include と通常のファイル include は併用できます。

独自の型は次のように定義します。

```toml
[spec_types.identifier]
regex_pattern = '[a-zA-Z][a-zA-Z0-9]*'

[cli]
key = "MyApp"

[cli.search]
args = [
  {key = "where", option = "--where", spec_type = "identifier"},
  {key = "ignore", option = "--ignore", spec_type = "identifier"},
]
```

正規表現は Python の `re.fullmatch` で値全体に適用されます。省略された任意の値は
検証せず、複数値は各要素を検証します。定義の不正な正規表現や include 間の名前の
重複は読み込み・解決時にエラーとなります。レジストリとの名前の重複は検証時に
エラーとなります。このフックは値を変換しません。省略されていない値については、
レジストリ型には値全体が渡されます。

既存の TOML 仕様型には、別名を定義できます。

```toml
[spec_types.my_identifier]
extends = "identifier"
```

別名は参照先の検証を継承し、引数の仕様型名は別名のままです。自前フックで
`default_pre_dispatch_hook` を先に呼べば、`my_identifier` 固有の検証を追加できます。
参照先は include からも指定できます。未定義の参照先、循環参照、`extends` と
他のフィールドの併用はエラーです。レジストリのみの型は参照できません。

仕様型には、代わりに空でない文字列の選択肢を定義できます。

```toml
[spec_types.color]
choices = ["red", "green", "blue"]
```

引数は選択肢を継承し、引数側の `choices` で部分集合に絞り込めます。
`choices` と `regex_pattern` は同時に指定できません。両バックエンドとも明示的な
入力の選択肢を検証するため、事前フックを無効にしてもその検証は残ります。
標準フックは省略されていない default や bind の値も検証します。

`base_type = "num"` では整数の選択肢を指定できます。

```toml
[spec_types.one_to_three]
base_type = "num"
choices = [1, 2, 3]
```

CLI の入力は Python の `int()` で比較しますが、ハンドラーに渡す値は変換しません。
小数の選択肢はまだサポートしていません。

代わりに整数の値域を指定できます。

```toml
[spec_types.port_number]
base_type = "num"
min = 1
max = 65535
```

境界値を含み、片側だけの指定も可能です。値域は仕様型の `choices` や
`regex_pattern` と同時に指定できません。値域の検証は事前フックが行うため、
フックを無効にすると値域の検証も無効になります。小数の値域には未対応です。

アプリ側では、存在するファイルやディレクトリの仕様型を定義できます。

```toml
[spec_types.existing_file_path]
base_type = "posix_path"
exists = true
kind = "file"  # 省略するとファイルまたはディレクトリ
suffixes = [".toml"]  # 省略可能。kind = "file" が必要
```

`kind = "directory"` ではディレクトリを要求します。標準の事前フックが存在を
確認し、シンボリックリンクはたどります。相対パスの基準はプロセスの作業
ディレクトリです。ファイルを開くことや、その後の存在は保証しません。
`suffixes` は大文字小文字を区別してファイルの末尾を制限し、REPLのパス補完にも
反映されます。フックを無効にするとこれらの確認も無効になります。

## 🖥 対話モード（REPL）

Tab補完と色付きプロンプトを含む対話機能を使う場合は、`repl` extraを
インストールします。

```bash
pip install "cli-def[repl]"
cli-def repl --file your_cli.toml
yourcli> :help
yourcli> command arg1 --option value
```

アプリケーションのコマンドと衝突しないよう、REPL組み込みコマンドは `:`
名前空間に予約されています。

- `:help [command]`
- `:load path`
- `:reload`
- `:save [path]`
- `:eval [expression]`
- `:exit` / `:quit`

evalモードへ入る短縮入力として従来の `>` も利用できます。`> expression` で
一行だけ評価することもできます。

利便性のため、アプリケーション側に同名のコマンドまたはaliasが定義されていない
場合、`help`、`exit`、`quit` はコロンなしでも組み込みとして動作します。衝突する
場合はコロンなし入力がアプリケーションコマンドになり、`:help`、`:exit`、`:quit`
で組み込みを強制できます。`load` と `save` は常にコロン付きのみです。

### アプリケーションへの組み込み

TOMLからCLI定義を読み込み、`CliSession.repl()` を呼び出すと、アプリケーション内で
REPLを起動できます。`fallback_handler` はコマンド固有のハンドラが見つからない場合に
呼ばれる処理です。

```python
from cli_def.ops import load_cli_def_path
from cli_def.runtime import CliHandlerResult, CliSession


def dispatch(event):
    value = event.params.get("value")
    print(value)
    return CliHandlerResult.make_result(event, "value", data=value)


cli_def = load_cli_def_path("your_cli.toml")
if cli_def is None:
    raise SystemExit("your_cli.toml を読み込めません")

session = CliSession(
    cli_def,
    fallback_handler=dispatch,
    cli_def_file="your_cli.toml",
)
session.repl(prompt="yourcli> ")
```

`cli_def_file` を指定すると、REPLの `:reload` コマンドから同じファイルを再読み込み
できます。結果は `session.result_store` に保存され、`:eval` で入る安全なevalモードから
参照できます。evalモードでは `out`、`raw_out`、`_`、safe builtin、Python
キーワード、結果オブジェクトの属性、辞書キーもTab補完できます。正常に評価された式の
結果は `out` に追加されます。単純な値参照（`_`、`out[0]`、`_["key"]` など）と
失敗した式は追加されません。`out[n]` に対応する入力は `in[n]`（または `In[n]`）
から参照できます。

セッション履歴はJSON Lines形式で保存できます。

```text
cli-def> :save
[saved] repl-journal.jsonl

cli-def> :save session.jsonl
[saved] session.jsonl
```

各行には入力、結果、コマンドの `defpath`、種類、メッセージが含まれます。
`:save` は既定でカレントディレクトリの `repl-journal.jsonl` へ上書き保存します。

補完できる仕様型をアプリケーション側で持つ場合は、セッション作成時または作成後に
補完providerを登録できます。

```python
session.register_spec_type_completer(
    "search_kind",
    lambda context: [
        ("source", "アプリケーションソース"),
        ("tests", "テストファイル"),
    ],
)
```

セッション生成時にまとめて渡す場合は、`spec_type_completers={"search_kind":
complete_search_kind}` を指定できます。

provider は候補の文字列、または `(値, 説明)` の組を返します。`context` から
`spec_type`、`argument`、`executable`、`prefix`、`completed_tokens` を参照できます。
`extends` を使ったaliasも、解決後の仕様型名で登録できます。`posix_path` 型では
組み込みのファイル・ディレクトリ補完が使用されます。

## 🔁 別の CLI を実行（CLI チェーン）

```bash
cli-def --version
cli-def run example.toml -- command arg1 arg2
```

- `--` は cli-def の引数と対象 CLI の引数を区切ります
- 残りの引数は次の CLI に引き渡されます

## 📚 ドキュメント

完全なドキュメントと設計の詳細は GitHub で参照できます:

https://github.com/tomesoft/cli-def

- DSL 仕様
- アーキテクチャ
- 使用例
- 開発メモ

## 📌 ロードマップ

[TODO の日本語版](TODO.ja.md)を参照してください。

## 🤝 貢献

貢献を歓迎します！

## 📄 ライセンス

MIT License
