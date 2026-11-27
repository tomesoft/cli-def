# cli-def

[English](README.md)

argparse / click バックエンド向けの統一されたランタイムと REPL を備えた、CLI 構造を定義するための宣言的 DSL です。

プロジェクトページ:
https://cli-def.tomesoft.net

ソースコード:
https://github.com/tomesoft/cli-def

## 0.2.0 の新機能

- Resolved モデル層を導入
- パラメータのバインド（`bind`）を追加
- `validate` コマンドを追加
- 継承（`inherit_from`）を改善
- 相対パス（`../`）のサポートを追加
- ヘルプとダンプの出力を改善
- `_early` 解析フェーズを導入

## 0.3.0 の新機能（予定）

- **spec_type 属性**: 引数値の仕様型（specification type）バリデーションをサポート
  - カスタム仕様型の登録と実行時バリデーション
  - 組み込み仕様型: `path`, `integer`, `port`
  - ユーザアプリケーション固有の検証ルール定義に対応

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

## 🚀 クイックスタート（デモ）

```bash
cli-def demo beginner
```

beginner プロファイルは beginner.toml を読み込みます（詳細は GitHub リポジトリを参照してください）。

```text
Type 'help' to list commands, 'exit' to exit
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

## 🖥 対話モード（REPL）

```bash
cli-def repl --file your_cli.toml
yourcli> help
yourcli> command arg1 --option value
```

## 🔁 別の CLI を実行（CLI チェーン）

```bash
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
