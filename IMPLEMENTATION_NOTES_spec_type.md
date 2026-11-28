# spec_type 属性の実装

> この文書は初期実装時点の記録です。現在の仕様と使い方は
> [仕様書](docs/spec.md#411-spec_type-field) と [README](README.ja.md) を参照してください。

## 概要

option定義に `spec_type` 属性を追加し、ユーザアプリケーション固有の値バリデーション・変換機構をランタイムで実行できるようにしました。

例えば、複数のオプション（`--where`、`--ignore`など）で同じ意味のパス指定を扱う場合、それぞれに同じ検証ロジックを適用できます。

## 実装内容

### Phase 1: モデル層への spec_type フィールド追加

**変更ファイル:**
- `src/cli_def/core/models/raw/argument_def.py`
- `src/cli_def/core/models/generic/argument_def.py`
- `src/cli_def/core/models/resolved/argument_def.py`
- `src/cli_def/core/models/protocols.py`

**変更内容:**
- 3つのモデルレイヤー（Raw, Generic, Resolved）に `spec_type: str|None` プロパティを追加
- `_KNOWN_FIELDS` に "spec_type" を追加
- ArgumentDefProtocol に spec_type プロパティを追加
- パーサーが TOML から spec_type を認識するように対応

**例:**
```toml
args = [{key="path", option="--path", spec_type="path"}]
```

### Phase 2: 仕様型レジストリ機構の構築

**新規ファイル:** `src/cli_def/core/models/spec_type.py`

**主要クラス:**

1. **SpecType Protocol**
   ```python
   class SpecType(Protocol):
       def validate(self, value: Any) -> Any:
           """バリデーション・変換ロジック"""
       def describe(self) -> str:
           """ヘルプ表示用説明"""
   ```

2. **SpecTypeRegistry**
   - `register(name: str, spec_type: SpecType)`: 仕様型を登録
   - `validate(spec_type_name: str, value: Any)`: バリデーション実行
   - `describe(spec_type_name: str)`: 説明取得
   - `get(name: str)`, `has(name: str)`, `unregister(name: str)`

3. **グローバルレジストリ**
   ```python
   registry = get_spec_type_registry()  # グローバルインスタンス取得
   reset_spec_type_registry()           # テスト用リセット
   ```

### Phase 3: ランタイム統合

**新規ファイル:** `src/cli_def/runtime/spec_type_support.py`

**主要関数:**

1. **validate_argument_spec_types(event: CliEvent, registry_override=None)**
   - イベント内のパラメータをspec_typeに対してバリデーション
   - エラー情報を辞書で返す（バリデーション失敗時）
   - エラーを記録しつつ処理を継続

2. **transform_argument_values(event: CliEvent, registry_override=None)**
   - パラメータをspec_typeで変換
   - バリデーション失敗時は ValueError を raise

### Phase 4: 組み込み仕様型

**新規ファイル:** `src/cli_def/core/models/builtin_spec_types.py`

**組み込み型:**

1. **PathSpec**: ファイル/ディレクトリパス検証
   - 存在確認はしない（ハンドラー側で実装）
   
2. **IntegerSpec**: 整数値検証・変換

3. **PortSpec**: ネットワークポート検証（1-65535）

4. **ChoiceSpec**: 選択肢検証（リスト初期化時）

**登録ヘルパー:**
```python
from cli_def.core.models import register_builtin_spec_types
register_builtin_spec_types(registry)
```

## 使用例

### 1. TOML 定義

```toml
[cli]
key = "MyApp"
args = [
    {key="input", option="--input", spec_type="path", help="Input file path"},
    {key="port", option="--port", spec_type="port", help="Server port"},
]
```

### 2. ハンドラー実装

```python
from cli_def.runtime import cli_def_handler, CliEvent, transform_argument_values

@cli_def_handler
def my_command(event: CliEvent):
    # Option A: バリデーションのみ（エラーを記録して処理継続）
    errors = validate_argument_spec_types(event)
    if errors:
        for key, msg in errors.items():
            print(f"Warning in {key}: {msg}")
    
    # Option B: 変換（失敗時は例外）
    try:
        params = transform_argument_values(event)
        input_path = params["input"]  # str
        port = params["port"]          # int
    except ValueError as e:
        return CliResult(success=False, error=str(e))
```

### 3. カスタム仕様型の登録

```python
from cli_def.core.models import get_spec_type_registry

class MyPathSpec:
    def validate(self, value):
        # アプリケーション固有のパス検証
        if not is_valid_app_path(value):
            raise ValueError(f"Invalid path for this app: {value}")
        return normalize_path(value)
    
    def describe(self):
        return "App-specific path format"

registry = get_spec_type_registry()
registry.register("app_path", MyPathSpec())
```

## テスト

**新規テストファイル:**
- `tests/cli_def/core/models/spec_type_test.py` (7 tests)
- `tests/cli_def/core/models/builtin_spec_types_test.py` (10 tests)
- `tests/cli_def/runtime/spec_type_support_test.py` (6 tests)

**既存テスト更新:**
- `tests/cli_def/core/parsers/parser_test.py`: spec_type の TOML 解析確認
- `tests/cli_def/core/resolver/resolver_test.py`: spec_type の resolver 層での伝播確認

**全体:** 154 テスト成功

## 設計上のポイント

### 1. 3層モデルでの一貫性
- Raw層: TOML パース後のモデル
- Generic層: 型パラメータをサポートする基底層
- Resolved層: テンプレート継承・バインド後の確定モデル
- すべてのレイヤーで spec_type を一貫して扱う

### 2. プロトコルベースの拡張性
- `SpecType` は Protocol（Structural Subtyping）
- ユーザーアプリは型をダック・タイピング可能
- ABC や基底クラス継承は不要

### 3. グローバルレジストリ
- テスト時にもリセット可能
- カスタム仕様型を実行時に登録
- 複数のアプリケーションインスタンスで共有

### 4. ランタイム検証の柔軟性
- バリデーションのみ（エラーを記録して継続）
- 値の変換（バリデーション失敗時は例外）
- カスタムレジストリをハンドラーに渡すこともできる

## ドキュメント

- `docs/spec.md`: TOML 仕様に spec_type フィールドの説明を追加
- `README.ja.md`: 新機能説明とサンプルコード

## 今後の拡張可能性

1. **ビルダー層との統合**
   - ArgparseBuilder / ClickBuilder で spec_type を活用
   - argparse の type パラメータへの自動マッピング

2. **バリデーション規則の定義**
   - spec_type ごとのエラーハンドリングルール
   - ヘルプテキストの自動生成

3. **複合仕様型**
   - 複数の spec_type を組み合わせた検証
   - 条件付きバリデーション

4. **ストリーミング検証**
   - 複数値（mult > 1）の場合の各要素検証
