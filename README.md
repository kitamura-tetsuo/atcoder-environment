# AtCoder Environment

[![CI](https://github.com/kitamura-tetsuo/atcoder-environment/actions/workflows/ci.yml/badge.svg)](https://github.com/kitamura-tetsuo/atcoder-environment/actions/workflows/ci.yml)

PythonでAtCoderに取り組むための、問題準備・サンプル実行・差分テスト・反例縮小・計測をまとめた環境です。Docker Compose、VS Code Dev Containers、ローカルのuvで同じ `ac` コマンドを使えます。

**「WAになったが理由が分からない」を、自分の手元で再現できる小さな入力に変える**のが目的です。公式の隠しテストや提出時の実行ログを取得する機能ではありません。

## できること

| 機能 | コマンド / 実装 |
| --- | --- |
| 配列・木の問題用フォルダー作成 | `ac new` |
| 問題URLから作業フォルダーとサンプルを準備 | `ac prepare` / online-judge-tools |
| 対応する問題の制約を取り込み、生成器を作成 | `ac prepare` / `ac constraints` |
| AHC公式ツールの取得・ビルド、入力生成・得点評価 | `ac prepare` / `ac stress` / `ac bench` |
| 固定入力セットの評価・MLflowでの実験管理 | `ac test`（回帰テスト追加は `--regression`） |
| 境界ケース・ランダム入力を愚直解と比較 | `ac stress` / Hypothesis |
| 入力の制約を保ちながら反例を縮小 | `ac stress` の標準動作 |
| 入力・期待値・標準出力・stderr・判定・時間を保存 | `.ac/runs/` |
| seed・主要ソースのスナップショット・バージョンを保存 | `environment.json` / `sources/` |
| 保存した反例を修正後の解答で再実行 | `ac replay` |
| 反例を継続的に実行する回帰テストに追加 | `ac promote` |
| 入力サイズ・分布ごとの時間とRSSをCSVに保存 | `ac bench` |
| 遅い入力を自動縮小し、行単位の時間を計測 | `ac bench` / Hypothesis / line_profiler |
| 問題文から入出力コード・生成器の下書きを作成 | `ac template` / online-judge-template-generator |
| 木・乱数用の追加ヘルパー | CYaRon / onlinejudge_random |
| 提出 | `ac submit` / ojの対話的な確認付き |

実行時に生成AIを呼ぶ機能はありません。問題固有の解答と正しい愚直解は自分で記述します。入力制約は対応する形式または確認済みの問題なら自動で取り込み、未対応の場合は手動で記述します。AHCでは公式の生成器・採点器・対話テスターを利用し、得点と実行時間を確認できます。

## AtCoderのPython環境に合わせる

[公式のCPythonインストールスクリプト（2025年10月言語更新）](https://img.atcoder.jp/file/language-update/2025-10/082-3-13_cpython.toml) に基づき、CPython 3.13.7 と公式43ライブラリ（42件のバージョン指定、1件のGitコミット指定）を固定しています。`pyproject.toml` の `judge` グループを既定でインストールし、`uv.lock` で依存関係を解決済みの版に固定します。

- NumPy 2.2.6、SciPy 1.16.1、PuLP 3.2.2、pandas 2.3.2、Numba 0.61.2、PyTorch 2.8.0+cpu など。
- `ac-library-python` は公式のGitコミットに固定。PyTorchは公式CPU版の配布元を使用。
- Hypothesis、oj、line_profilerなどのローカル検証ツールは別の依存定義で管理し、同じ仮想環境にインストールします。公式ライブラリと重複する依存関係のバージョンは統一します。ローカル専用ライブラリが提出先で利用できるという意味ではありません。
- `ac doctor` はCPythonの版、公式ライブラリのインストール版、Gitコミットを検証します。実行ログの `environment.json` にも結果を保存します。

Pythonの最適化ビルド、OS、CPUなどは本番と同一ではありません。Numbaは同バージョンの通常のPyPI配布版であり、公式環境独自のCUDA削除パッチは適用していません。PyPyおよびCodonの環境はこの設定の対象外です。PuLP 3.2.2 は内部の `pulp.__version__` が古い値を返すため、インストール版は `importlib.metadata.version("PuLP")` で確認します。

既存のDev Containerを更新するには **Dev Containers: Rebuild Container** を実行してください。Pythonのバージョンが変わるため、単なる `git pull` では既存コンテナーのインタープリターは更新されません。

## まず動かす：Docker Compose

Docker EngineとCompose v2が使えるLinuxを想定しています。

```bash
 git clone https://github.com/kitamura-tetsuo/atcoder-environment.git
 cd atcoder-environment

 # Match ownership of files created through the workspace bind mount.
 export LOCAL_UID="$(id -u)"
 export LOCAL_GID="$(id -g)"
 docker compose build

 docker compose run --rm dev ac doctor
 docker compose run --rm dev ac test examples/pair-sum
 docker compose run --rm dev ac stress examples/pair-sum --seed 42
```

続けて、意図的に間違えた解答を試します。

```bash
 docker compose run --rm dev ac stress examples/pair-sum \
   --solution 'python buggy.py' --seed 42
```

最後のコマンドは **WAを発見して終了コード1を返すのが正常**です。例えば次の入力まで縮小されます。

```text
3 0
0 0 0
```

この例題は「和が0になる添字の組の個数」を数えます。期待値は `3`、重複を数え落とす `buggy.py` の出力は `2` です。実際に選ばれる反例は探索条件に依存します。

コマンドを何度も実行する場合は、コンテナーのシェルを開くと簡単です。

```bash
 docker compose run --rm dev bash
 ac test examples/pair-sum
 ac stress examples/pair-sum --seed 42
```

依存関係は `/opt/venv` にあり、作業フォルダーのマウントで隠れません。コンテナーは非rootユーザーで実行し、ホームディレクトリーは名前付きボリュームに保持します。

## VS Codeで使う

1. リポジトリをVS Codeで開く。
2. **Dev Containers: Reopen in Container** を実行する。
3. **Tasks: Run Task** から `AtCoder: Run sample tests`、`AtCoder: Stress test and shrink` などを選ぶ。

初回はDockerイメージをビルドします。LinuxでUID/GIDをVS Codeの起動環境に引き継げない場合は、次のようにローカルの `.env` に保存できます。このファイルはGit管理対象外です。

```bash
 tee .env > /dev/null <<EOF
LOCAL_UID=$(id -u)
LOCAL_GID=$(id -g)
EOF
```

タスクは `uv run --frozen ac ...` を呼ぶため、ホスト側でuvをセットアップした場合にも使えます。問題ディレクトリーを尋ねられたら、まず `examples/pair-sum` を指定してください。

### VS Code のブレークポイントでデバッグする

1. 対象問題の `main.py` をエディターで開き、停止したい行にブレークポイントを置きます。
2. 「実行とデバッグ」（Ctrl+Shift+D）で **AtCoder: Debug latest failure or tests** を選び、F5 を押します。
3. 対象問題の最新の実行ログに応じて、次の入力が自動選択されます。ブレークポイントで停止し、変数の確認、ステップ実行、続行（F5）ができます。

| 最新の実行ログ | デバッグする入力 |
| --- | --- |
| `ac stress` で失敗 | 保存された反例。縮小後の `failure/input.txt` を優先 |
| `ac bench` で失敗 | 失敗した各分布の入力を順に実行。再現確認済みの縮小入力を優先し、なければ元の失敗入力 |
| `ac stress` の参照解がエラー | `oracle-error/input.txt` を現在の参照解へ渡す |
| 最新が成功・反例なし、`ac test` / `ac run`、または保存された失敗入力なし | `test/` のサンプル・回帰テスト |

「最新」は、その問題の `.ac/runs/` 内の実行開始日時で判定します。最新が成功していれば、それ以前の失敗へ戻りません。ベンチマークの `slow` 判定だけで正常終了した入力や、プロファイル用の実行結果は自動選択しません。解析中に中断した実行でも、失敗した入力が保存されていれば利用します。

失敗入力は、`atcoder.toml` の現在の解答コマンド（参照解の失敗なら現在の参照解コマンド）へ標準入力として渡します。保存当時のソースではなく、修正中のコードをデバッグできます。対象入力・分布・過去の判定はターミナルと `.ac/logs/ac.log` に表示します。デバッグ自体は新しい実行ログを作らないため、次の `ac stress` / `ac bench` / `ac test` などを行うまでは、F5で同じ入力を再利用できます。

サンプルへのフォールバックでは、以前の練習環境と同じ online-judge-tools を使います。`judge.py` がある場合は対話型ジャッジを優先します。`main.py` 単体を実行したい場合は **Python Debugger: Current File** を選びます。

Dev Container では設定済みの `/opt/venv/bin/python`、ローカルでは `uv sync --frozen` 後に **Python: Select Interpreter** で `.venv/bin/python` を選んでください。VS Code Python Debugger（debugpy）の subprocess 機能で解答へ追従します。ブレークポイントで停止できるよう、デバッグではacの時間・メモリ制限を適用しません。性能の再計測や修正後の合否確認には通常の `ac test` / `ac stress` / `ac bench` を使ってください。

## Dockerを使わない場合

Linux x86_64、CPython 3.13.7、[uv](https://docs.astral.sh/uv/getting-started/installation/) が必要です。その他のOS・アーキテクチャでは同じLinux x86_64のDocker環境を利用してください。

```bash
 uv sync --frozen
 uv run --frozen ac doctor
 uv run --frozen ac test examples/pair-sum
 uv run --frozen ac stress examples/pair-sum --seed 42
```

以下の説明では `ac` と略記します。ホストからは `uv run --frozen ac`、コンテナーを起動せず直接呼ぶなら `docker compose run --rm dev ac` に置き換えてください。ネイティブWindowsではDockerまたはWSLを使ってください。

## URLで問題を指定する

問題フォルダーを指定するコマンドは、**問題URLでも指定できる**ようになっています。リポジトリのルートでは、例えば次の2つは同じ作業フォルダーを指定します。

```bash
 ac test https://atcoder.jp/contests/abc485/tasks/abc485_c
 ac test problems/abc485/abc485_c
```

URLは、コマンドを実行した場所の `problems/<コンテストID>/<問題ID>` に対応します。すでにその問題の作業フォルダー内にいて、`atcoder.toml` のURLが一致している場合は、現在のフォルダーを使います。`?lang=en`、末尾の `/`、`#...` の有無で別の問題にはなりません。フォルダーの直接指定と、省略時の `.` も引き続き使えます。

別の保存先を使う場合は、URLと一緒に `--directory`（`-d`）を指定します。

```bash
 ac prepare https://atcoder.jp/contests/abc485/tasks/abc485_c -d work/different-neighbor
 ac stress https://atcoder.jp/contests/abc485/tasks/abc485_c -d work/different-neighbor
```

`ac new URL` はオフラインで作業フォルダーを作成します。`ac constraints URL`、`ac download URL`、`ac template URL` も作業フォルダーがなければ作成し、それぞれ制約取得・サンプル取得・コードの下書き生成を行います。`test`、`stress`、`bench`、`run`、`replay`、`promote`、`submit` は準備済みの作業フォルダーを使います。環境全体を確認する `ac doctor` に問題URLは不要です。

## 問題を解く流れ

### 1. 作業フォルダーを作る

オフラインで準備する場合：

```bash
 ac new problems/practice
 ac new problems/tree-practice --template tree
```

AtCoderのサンプルと、対応する入力制約も取得する場合：

```bash
 ac prepare https://atcoder.jp/contests/abc485/tasks/abc485_c
```

作成先は新規または空のフォルダーに限ります。取得に失敗しても作業フォルダーは残り、サンプルは `ac download <問題URL>`、制約は `ac constraints <問題URL>` で再試行できます。自分で `test/sample-1.in` と `test/sample-1.out` を置くこともできます。

```bash
 ac download https://atcoder.jp/contests/abc485/tasks/abc485_c
```

| ファイル | 自分で編集する内容 |
| --- | --- |
| `main.py` | 提出する高速な解答 |
| `brute.py` | 小さい入力に対する、単純で正しい参照解 |
| `constraints.toml` | 自動取り込みした公式制約と、小規模テスト用の上限 |
| `cases.py` | 自動生成器への接続、または手書きの入力形式・制約・境界ケース |
| `atcoder.toml` | 実行コマンド、時間制限、比較方法など |
| `test/*.in`, `test/*.out` | サンプルと回帰テスト |

標準の配列テンプレートでは `ac prepare` が制約の取り込みも試みます。対応形式は後述の「制約の自動取り込み」の範囲に限り、**未対応の条件を読み飛ばして成功扱いにはしません**。未対応ならサンプルを残して終了コード2になり、`cases.py` に生成される問題別の設定欄と TODO を完成させる必要があります。制約の取り込みを省略する場合は `--no-constraints`、木の例を使う場合は `--template tree` を指定してください。どちらの場合も入力コードの生成は試みます。初期の `main.py` は空文字列を返し、`NotImplementedError` を出しません。参照解の `brute.py` は実装するまで `NotImplementedError` を出します。

**初期の配列・木の `cases.py` をそのまま使った `ac stress` / `ac bench` は、実行前にエラーになります。** 古い版で作った作業フォルダーも対象です。制約の自動取り込みに失敗した後、例の整数配列を別形式の問題に入力してしまうことを防ぎます。`ac constraints <問題URL>` で対応する生成器を作るか、`cases.py` の入力形式・範囲を問題に合わせて実装してください。コメントや空白だけの変更では設定済みとはみなしません。サンプルだけを使う `ac test` は生成器の設定前でも実行できます。`ac test --gen N` は設定済みの生成器と参照解が必要です。

### 入力形式から `main.py` を生成する

`ac prepare` と `ac constraints` は、英語問題文の Input 節を構文解析し、未編集の `main.py` に読み取りコードを入れます。制約の全条件に対応できるかどうかとは独立して解析するため、制約の取り込みに失敗しても入力形式が対応範囲内なら読み取りコードを生成できます。`ac new` は引き続き通信を行わないため、共通の初期テンプレートだけを作ります。

例えば [ABC389 E — Square Price](https://atcoder.jp/contests/abc389/tasks/abc389_e?lang=en) の `N M` / `P_1 ... P_N` は、共通の `inp()`・`ii()`・`mi()`・`li()` を使う次の形になります。

```python
def solve() -> str:
    n, m = li()
    p = li()

    # TODO: Implement the optimized solution and return the output.
    return ""
```

整数の単独行・複数値の行、横に並ぶ配列、繰り返し行、文字列、文字列グリッド、数値行列を扱います。変数名は基本的に小文字にし、Pythonの予約語や入力ヘルパーとの衝突を避けます。繰り返し行の各列は、問題文の変数名に対応する配列に保存します。入力形式の構文木で行と繰り返しを決め、型は制約の記述やサンプルから判断します。数字だけの文字列でも、文字列と明記されていれば整数に変換しません。

未編集の旧テンプレートも更新対象です。編集済みの `main.py` は保持し、生成した下書きへのパスをログに表示します。制約取り込み時は `.ac/constraints/<ID>/input/main.py`、入力コードだけの生成時は `.ac/input/<ID>/main.py` に下書きと解析結果を残します。入力構造や型を確定できない形式では、不完全な読み取りコードを挿入せず理由をログと `report.json` に記録します。問題の解法と出力は、自分で `solve()` に実装してください。

### 制約の自動取り込み：ABC485 Cの例

[ABC485 C — Different Neighbor](https://atcoder.jp/contests/abc485/tasks/abc485_c?lang=en) の入力は、要素数 `N` と長さ `N` の整数配列 `C` です。新規作成なら上の `ac prepare` でサンプルと一緒に取り込めます。制約だけを取得・更新する場合は次を実行します。

```bash
 ac constraints https://atcoder.jp/contests/abc485/tasks/abc485_c
```

公式制約は次の `constraints.toml` に変換されます。`max = "N"` は、そのケースの要素数を上限にする指定です。

```toml
version = 1

[problem]
url = "https://atcoder.jp/contests/abc485/tasks/abc485_c"

[size]
name = "N"
min = 2
max = 300000

[values]
name = "C"
min = 1
max = "N"
min_distinct = 2

[testing]
max_size = 30
```

| 問題に書かれた条件 | 設定 |
| --- | --- |
| `2 ≤ N ≤ 3 × 10^5` | `[size] min = 2`, `max = 300000` |
| `1 ≤ C_i ≤ N` | `[values] min = 1`, `max = "N"` |
| 色が2種類以上 | `[values] min_distinct = 2` |
| 入力はすべて整数 | 整数配列用の生成器を使用 |
| 愚直解との比較を小さい入力で行う | `[testing] max_size = 30`（公式制約ではなくテスト設定） |

`N` を選んだ後で `1..N` の値を生成するので、Hypothesisが `N` を縮小しても `C_i ≤ N` が保たれます。`min_distinct = 2` は「全要素が同じ」を除外します。先頭の2要素を異なる値に固定せず、長い同色区間も生成します。境界ケースには、端・中央の1個だけ色が違う配列、交互の配列、上限値を含む配列などを用意します。

通常は `constraints.toml` を確認・調整すればよく、生成された `cases.py` を直接書く必要はありません。愚直解が十分速い場合は `[testing] max_size` を増やしてください。初回の取り込み時にも `--max-size 100` のように指定できます。

```bash
 ac stress https://atcoder.jp/contests/abc485/tasks/abc485_c --max-examples 1000 --seed 42
 ac bench https://atcoder.jp/contests/abc485/tasks/abc485_c --sizes 1000,10000,300000 --seed 42
```

上の実行には `main.py` と `brute.py` の実装が必要です。差分テストの乱数・境界ケースは小規模上限を使い、`bench` は公式制約の範囲で指定サイズを使います。`bench` は愚直解を実行せず、既定で値の種類数・偏り・並び順を変えた複数の入力分布を調べます。

### 文字列の制約の自動取り込み：ABC485 Dの例

[ABC485 D — ABC|ABC|ABC](https://atcoder.jp/contests/abc485/tasks/abc485_d?lang=en) の入力は、整数 `N` と、`A`・`B`・`C` からなる長さ `N` の文字列 `S` です。既存の作業フォルダーも次のコマンドで生成器を更新できます。

```bash
 ac constraints https://atcoder.jp/contests/abc485/tasks/abc485_d
 ac bench https://atcoder.jp/contests/abc485/tasks/abc485_d
```

未編集の `main.py` には `n = ii()` と `s = inp()` を生成します。編集済みの解答と `brute.py` は保持します。自動生成される `constraints.toml` は配列用の `[values]` の代わりに `[string]` を持ちます。

```toml
version = 1

[problem]
url = "https://atcoder.jp/contests/abc485/tasks/abc485_d"

[size]
name = "N"
min = 3
max = 300000

[string]
name = "S"
alphabet = "ABC"

[testing]
max_size = 30
```

生成器は `N` と `S` を別々の行に出力し、文字列長と文字集合を検証します。ベンチマークは `3,10,100,1000,10000,100000,300000` を自動選択し、同じ文字の連続、交互、周期的な文字列、ブロック、乱数などを試します。文字列でもHypothesisによる差分テストと資源超過入力の縮小に対応します。

### ラベル付きグラフの制約の自動取り込み：ABC485 Eの例

```bash
ac constraints https://atcoder.jp/contests/abc485/tasks/abc485_e
ac bench https://atcoder.jp/contests/abc485/tasks/abc485_e
```

`N M` の行と、続く `M` 行の `U_i V_i C_i` を持つ入力に対応します。ABC485 E の `constraints.toml` には次の設定が生成されます。

```toml
version = 1

[problem]
url = "https://atcoder.jp/contests/abc485/tasks/abc485_e"

[vertices]
name = "N"
min = 2
max = 200000

[edges]
name = "M"
min = 1
max = 200000
source = "U"
target = "V"
label = "C"
endpoint_min = 1
endpoint_max = "N"
label_min = 1
label_max = "M"
allow_self_loops = false
allow_parallel = true

[testing]
max_size = 30
```

頂点数と辺数は独立です。自己ループを生成せず、多重辺は許容します。差分テストでは両方の個数を `max_size` 以下に制限し、すべての辺の端点とラベルを再検証します。

ベンチマークの `size` は辺数 M を意味します。既定の `--pattern all` は鎖状（`default`）、閉路（`cycle`）、入出力スター（`star_in` / `star_out`）、ハブに異なる色・同じ色・2色を集中（`hub_distinct` / `hub_same` / `hub_two`）、多重辺（`parallel`）、少ない頂点に多数の辺（`dense`）、最大頂点数と指定辺数（`sparse`）、乱数（`random`）を試します。時間・メモリ超過時は Hypothesis で辺数、頂点数、色数、seed を縮小します。公式上限を超える `--sizes` の指定は M だけを緩め、N の公式範囲は維持します。

このモデルは端点がそれぞれ 1..N、ラベルが 1..M、自己ループ禁止が明示された3整数の辺リストに限ります。単純グラフ・連結性・木・追加の重み制約などを推測して読み飛ばすことはありません。

#### 再利用するパーサーと対応範囲

- 入力形式の解析：既存の [online-judge-template-generator](https://github.com/online-judge-tools/template-generator) の構文木を使用します。
- 数式の解析：既存の [SymPy `parse_latex`](https://docs.sympy.org/latest/modules/parsing.html#sympy.parsing.latex.parse_latex) を `backend="antlr", strict=True` で使用します。SymPy 1.14.0 / ANTLRランタイム4.11.1に固定し、`3 \times 10^5` などを解釈します。LaTeXパーサー自体は上流でexperimental扱いのため、受け入れる構文を限定してテストしています。
- この環境で追加した部分：不等式の上下限を入力変数に結び付ける処理、明示的に対応した自然言語条件、Hypothesisへの変換です。

汎用解析は従来の整数配列・文字列・ラベル付き辺リストに加え、複数の整数スカラー、独立した配列、固定幅の繰り返し行、先行変数に依存する上下限を扱います。

**ABC476〜ABC485の全70問**には、汎用解析に加えて、確認済みの構造化制約定義も利用できます。木、順列、文字列行列、異なる形式のクエリ、重複禁止、総和制約、複数テストケースなどを共通の生成器に変換します。特殊な条件は公式英語問題文の指紋（SHA-256）が一致する確認済み定義だけを使い、未知の問題や変更された問題文については推測による成功扱いをしません。解析方法は report.json の `method` に記録します。

構造化モデルの設定では `[size]` が主サイズと刻み幅、`[structured]` が入力生成の手順、`[testing]` が小規模テスト上限です。主サイズ以外の変数も制約に従って生成します。境界値、反復、偏り、乱数、木の形状などの代表的な分布を検査できます。任意の有効入力をすべて生成できる保証ではありません。サイズの範囲外指定では、構造を壊さず緩和できる独立した上限のみを緩和し、依存関係や刻み幅を破る指定は拒否します。

#### `cases.py` から設定箇所を確認する

取り込みの成否にかかわらず、`cases.py` の先頭に問題固有のガイドを出力します。入力形式、変数名・配列の長さ、変数ごとに対応する公式制約、実際の編集先を確認できます。全体条件や変数間の条件も含め、公式制約は `[C1]`、`[C2]` の番号付きで全文を残します。

例えば `N` の後に `N` 行の `L_i P_i` が続く問題なら、次の対応がファイル内に現れます。

| 入力変数 | 公式制約 | 生成に必要な設定 |
| --- | --- | --- |
| `N` | `1 <= N <= 6000` | 行数の上下限 |
| `L_i` | `1 <= L_i <= 10^9` | 各行の1列目の上下限、要素数 `N` |
| `P_i` | `1 <= P_i <= 10^9` | 各行の2列目の上下限、要素数 `N` |
| 小規模テスト上限 | 公式制約とは別のローカル設定 | 総当たり用の件数上限（初期値 `30`） |

**自動解析が成功した場合**、ガイドには `constraints.toml` の該当セクション・キーを表示します。設定の実体は従来どおり `constraints.toml` にあり、`cases.py` のコメント内の数値を書き換えても設定値は変わりません。構造化モデルの `[structured].steps` は変数名と上下限を読みやすい複数行 JSON で保存します。主サイズの範囲を変えるときは `[size]` と、ガイドに示す生成手順内の同名変数を揃えてください。小規模テストだけ軽くする場合は `[testing] max_size` を変更します。

**自動解析が未対応の場合**、未編集の配列・木のサンプルは、問題別の編集用雛形に置き換わります。

```python
# N: C1
# L_i: C2
# P_i: C3
PARAMETERS = {
    "N": {"min": 1, "max": 6000},
    "L": {"min": 1, "max": 1000000000},
    "P": {"min": 1, "max": 1000000000},
}

# This local cap is separate from the official bounds.
STRESS_MAX_SIZE = 30
CASES_CONFIGURED = False
```

安全に読み取れた定数の上下限だけを事前入力し、不明な値は `None` にします。`integer_bounds("L")` / `integer_strategy("L")` はこの設定を参照します。`None` は「無制限」ではなく、問題文を確認して実装すべき値です。文字列・依存する上下限・総和条件などは、先頭の公式制約と未解釈の条件を見て生成処理に反映してください。

`strategy()`、`serialize(case)`、`edge_cases()`、`benchmark_case(size, seed)` には、それぞれ何を実装するかの TODO が入ります。全条件と必須関数の実装を確認してから `CASES_CONFIGURED = True` に変更してください。`False` の間は、`ac stress` / `ac bench` は解答プログラムを実行する前に停止します。分布を増やすには `benchmark_patterns(size)`、縮小するには `benchmark_strategy(max_size, seed, pattern=...)` も実装します。

既に手で変更した生成器は、実装を保持して先頭のガイドだけを追加・更新します。再実行してもガイドは重複しません。未対応条件が追加された場合、変更のない自動生成バインディングは未設定の雛形へ戻し、古い制約のまま試験を続けることを防ぎます。既存の `constraints.toml` は保持します。このファイルがある場合、手動生成器に切り替えた後も `ac bench` の自動サイズ選択にはその範囲が使われるため、サイズ設定も確認・更新してください。`--sizes` で測定サイズを明示することもできます。ログと `report.json` の `manual_edits` にも、編集ファイル、入力形式、公式制約、変数別の対応表、必要な関数を保存します。

解析には英語版の問題文を使用します。任意の問題文を理解する機能ではなく、入力形式とConstraints欄の対応済み条件を変換する処理です。問題文の別の場所に条件がある場合も含め、生成した設定は確認してください。

`ac constraints` は解析に成功すると `constraints.toml` と `cases.py` を上書き更新します。解析元HTML、認識した条件、未解釈の条件、依存バージョンは `.ac/constraints/<ID>/report.json` と同じフォルダーに保存します。未解釈の条件があれば終了コード2となり、実行可能な生成器の代わりに上記の問題別ガイド・未設定雛形を作成します。

英語版ページをHTMLとして保存しておけば、通信せず再解析できます。

```bash
 ac constraints https://atcoder.jp/contests/abc485/tasks/abc485_c --html saved-task.html
```

### AHCの公式ローカルツールを使う

`ac prepare` は英語問題文の公式リンクからローカルツールZIPを取得し、Rustの `cargo build --release --bins` で `gen`・`vis`・存在する場合は `tester` をビルドします。DockerイメージにはRust 1.99.1を含み、AHC073のRust 2024 editionにも対応します。Dockerを使わない場合は新しいRust/Cargoを先にインストールしてください。取得には他のコマンドと同じoj認証済みセッションを使います。システムテスト用の空のA-Finalページは元のA問題へ解決します。

```bash
ac prepare https://atcoder.jp/contests/ahc073/tasks/ahc073_a

# Implement main.py, then validate official inputs and collect scores.
ac stress https://atcoder.jp/contests/ahc073/tasks/ahc073_a --max-examples 100 --seed 0 --budget 120
ac bench https://atcoder.jp/contests/ahc073/tasks/ahc073_a --cases 20 --repeat 3 --seed 0
```

同じAHC作業フォルダーで `prepare` を再実行できます。既存の解答・設定・編集した生成器を保ち、取得済みソースとビルド結果を再利用します。バイナリが失われた場合は再ビルドします。`--no-constraints` でも公式ツールの取得・ビルドは行い、配布済み入力の取り込みだけを省略します。ソース・ZIP・ビルドログ・manifestは問題フォルダーの `.ac/ahc/` 以下に保存します。初回ビルドにはRustクレート取得のための通信が必要です。

| コマンド | AHCでの動作 |
| --- | --- |
| `stress --max-examples N --seed S --budget B` | seed Sから連続する公式入力を生成し、最初の不正出力・実行失敗・スコア不一致、件数上限、時間予算のいずれかで終了 |
| `bench --cases N --seed S --repeat R` | N件を公式生成器で作成し、各入力をR回実行して得点・時間・メモリを保存。既定は10件×3回 |
| `bench --sizes 1,2,3 --repeat R` | 従来通り、取り込み済み公式入力の1始まりの番号を選択して評価。`--seed` はこの選択には影響しない |

通常形式は解答を実行した後に公式 `vis` で採点します。対話形式は公式 `tester` が解答プロセスと通信し、その出力記録を `vis` で検証します。`Score = 0` だけなら合法な0点として扱い、公式ツールが不正出力の診断を返した場合はWAとします。終了コード0の公式ツールでも不正な解答を成功扱いにしません。解答の時間・メモリ・出力量の制限は通常の実行と同様に適用し、対話形式の時間とRSSにはテスターと解答プロセス全体を含みます。

AHCの `stress` / `bench` は `brute.py` や手書きの `cases.py` を必要としません。問題の入力サイズや分布は公式生成器が決めるため、`--sizes` をN/Mの変更には使いません。Hypothesisによる縮小と自動プロファイルは行わず、失敗した公式入力をそのまま保存します。seedには0以上2^64未満の整数を指定し、生成範囲全体がこの範囲に収まるようにします。

#### 解答内で計算したスコアを公式スコアと比較する

最終的に出力した解答に対応する内部スコアを、標準エラーに独立した1行として出力すると、`ac stress` / `ac bench` が公式 `vis` のスコアと自動比較します。追加ライブラリやCLIオプションは不要です。

```python
# Report the score of the final answer, not the current search candidate.
print(f"AC_SCORE={internal_score}", file=sys.stderr)
```

`AC_SCORE=` の値は有限の整数・小数・指数表記に対応し、複数行ある場合は最後の行を採用します。通常のデバッグ出力は無視し、指定がなければ従来通り実行します。問題ごとの丸めは解答側で行い（AHC075なら `math.floor(plan.score)`）、比較時に許容誤差や丸めは適用しません。対話形式では公式testerが解答のstderrを転送する場合に比較できます。

- 一致: `MATCH`、不一致: `MISMATCH`。公式判定 `verdict=AC` は保持します。
- 不一致: `stress` は終了コード1で停止し、`failure/` に入力と実行結果を保存します。`bench` は残りも評価し、最終的に終了コード1を返します。
- 最後の報告値の書式が不正（NaNや無限大などを含む）: 公式判定がACなら `ERROR` として終了コード2で停止します。
- 公式判定がWA・TLEなどの場合は公式判定を優先し、内部スコアの一致判定は行いません。

各ケースの `result.json`、`summary.json` の `rows`、`results.csv`（stress）/ `benchmark.csv`（bench）に `score`（公式）、`internal_score`、`score_difference`（内部−公式）、`score_match`、`score_check`、`score_diagnostic` を保存します。比較できない場合の `score_match` / `score_difference` は null（CSVでは空欄）です。集計の `score_checks` に一致・不一致・未報告・不正・比較不可の件数を記録し、`passed` はスコア比較も含めた成功件数、`official_passed` と `scores` は公式ACの件数と得点集計です。

各実行の `.ac/runs/` 以下に入力、解答、stderr、判定、得点、時間、RSS、採点ツールのログ、`vis.html` を保存します。`summary.json` と `benchmark.csv` には各試行と得点の集計を保存します。ローカルの得点はその入力に対する公式ツールの得点であり、公開順位表の相対評価やシステムテスト結果を再現するものではありません。

配布済み入力の取り込みだけなら `ac constraints URL` を使えます。このコマンドはビルドを行わないため、`stress` / `bench` を使う前には `ac prepare URL` が必要です。保存済みのHTMLとZIPから取り込む場合は従来通り次を使います。

```bash
ac constraints https://atcoder.jp/contests/ahc073/tasks/ahc073_a --html statement.html --tools-zip tools.zip
```

### 2. 固定入力セットを評価し、実験を比較する（ABC / AHC 共通）

`ac test` は配布入力を固定順序で全件評価します。ABCはサンプル入出力、AHCは公式ツールZIPの配布入力と公式採点器を使用します。正誤・スコア・実行時間・最大RSSを記録し、途中でWAが出ても残りの入力を評価します。反例探索の `stress`、入力サイズや時間の診断用の `bench` とは独立した実験です。

```bash
# Official inputs only.
ac test https://atcoder.jp/contests/abc485/tasks/abc485_c
ac test https://atcoder.jp/contests/ahc073/tasks/ahc073_a

# Append 100 generated inputs to every distributed sample.
ac test https://atcoder.jp/contests/abc485/tasks/abc485_c --gen 100 --seed 42 --name baseline
ac test https://atcoder.jp/contests/abc485/tasks/abc485_c --gen 100 --seed 42 --name optimized --param algorithm=dp

# Evaluate the first 20 distributed inputs plus 10 generated inputs.
ac test https://atcoder.jp/contests/ahc073/tasks/ahc073_a --cases 20 --gen 10 --seed 42 --name baseline
```

| オプション | 共通の仕様 |
| --- | --- |
| `--cases N` | 配布入力の先頭N件。省略時は全件。生成件数とは独立 |
| `--gen N` | N件の生成入力を追加。省略時は0件、値なしの `--gen` は100件 |
| `--seed S` | 生成seed（省略時はatcoder.tomlのseed）。AHCはSからの連続seed |
| `--name NAME` | 実験内のRun名（省略時は実行ID） |
| `--param KEY=VALUE` | 任意の実験パラメーター。複数指定可能、解答への引数ではない |
| `--regression` | ABCで保存済みの回帰テストを追加 |
| `--no-track` | MLflowに登録せず、ローカルにのみ保存 |

ABCの生成入力は `cases.py` の `strategy()` と `serialize()` をHypothesisの固定seedで使用し、各入力の期待値は `brute.py`（または `--oracle`）で求めます。生成と評価を分離し、縮小・失敗時の打ち切りは行いません。有限の入力戦略が指定件数に達する前に尽きた場合は警告を表示して生成済み入力を繰り返し、件数を維持します。独立な入力数は `unique_inputs` で確認できます。生成器やHypothesisのバージョンが変われば同じseedでも入力が変わることがあるため、seedだけでなく `dataset_sha256` を比較してください。生成入力の正誤は参照解の正しさに依存します。参照解の異常終了は解答のWAとは別の `ORACLE_*` エラーです。

ABCの配布サンプルは `ac download` の記録（古い環境では `sample-N.in`）から判別します。配布サンプルの記録も番号付きファイルもないオフライン作業フォルダーでは従来どおり `test/*.in` を使います。

AHCの生成入力は公式 `gen` を使い、配布入力とともに公式 `vis`（対話問題では `tester` も）で評価します。`AC_SCORE=` の内部スコア比較も `stress` / `bench` と共通です。どちらも評価結果が揃ったRun同士を比較してください。

#### MLflow

Docker ComposeではMLflowサービスを自動起動し、永続ボリュームにSQLiteの実験履歴と成果物を保存します。解答用Python環境にMLflowの依存ライブラリは追加しません。ホスト側のブラウザーでは http://localhost:5000 を開きます（リモートサーバーではSSHまたはVS Codeのポート転送を使ってください）。公開範囲はホストのループバックに限定しています。

```bash
docker compose up -d mlflow
# From a shell outside Docker, use the host endpoint.
export MLFLOW_TRACKING_URI=http://127.0.0.1:5000
```

問題IDがExperiment名、`ac test` 1回がRunです。Runには評価条件・ソースSHA-256・任意パラメーター、データセットのSHA-256、合格数・合格率・時間・RSS・AHCの公式得点を登録します。ケース別指標は評価順（step）で記録し、正確な対応は `dataset.json` / `results.csv` で確認できます。異なるデータセット、評価件数、タイムアウト、メモリ上限のRunを直接比較しないでください。AHCで不正解があるRunの得点集計は公式ACのケースだけを含みます。

ローカルにも `.ac/runs/<実行ID>/` に `dataset.json`（入力・配布期待値のハッシュ）、`summary.json`、`results.csv`、`environment.json`、ソースと全実行結果を残します。生成入力は参照解の期待値とともに保存され、ケースごとの `reference_sha256` で期待値を比較できます。MLflowにはこれらの成果物と全ケースのZIPを登録します。設定済みのMLflowへの登録が失敗したときはローカル成果物を残し、`mlflow.json` にエラーを記録して終了コード2を返します。MLflow未設定のローカル実行では、ローカル成果物だけを保存します。

解答の失敗は終了コード1、ツールや参照解の失敗は2です。テストが0件の場合や配布期待出力が欠ける場合もエラーになります。

### 3. 愚直解と比較して反例を探す

```bash
 ac stress https://atcoder.jp/contests/abc485/tasks/abc485_c --max-examples 1000 --seed 42 --budget 120
```

`edge_cases()` を確認した後、Hypothesisの生成と縮小を実行します。境界ケースで失敗した場合も、同じ種類の失敗を起こす小さい入力を探します。

各ケースの解答と参照解は、標準で**2つの新しいプロセスを同時に起動**して比較します。ケース生成・探索・縮小の順序は変えず、プロセスの起動やimportにかかる待ち時間を重ねて検証件数を増やします。並列実行で時間切れになったケースは、両方のプロセスを終了してから逐次実行で再確認します。保存する反例も最後に逐次実行で再現確認します。Ctrl+Cでは実行中の両プロセスとその子孫を停止します。

CPUが強く制限されている環境や、解答と参照解が同じ一時ファイルを書き込む場合は、従来の逐次実行を選べます。

```bash
 ac stress problems/abc485/abc485_c --sequential --seed 42 --budget 120
```

ケースの評価が終わった時点で、前回の表示から5秒以上経過していれば、評価回数・毎秒の評価回数・経過時間を表示します。`summary.json` の `evaluations_per_second` に評価速度、`execution` に実行方式・解答と参照解の累積実行時間・時間切れの逐次再確認回数を保存します。累積時間はキャンセルされたプロセスを除き、最後の反例再現確認を含みます。同時実行した時間が重なるため、解答と参照解の時間の合計は全体の経過時間とは一致しません。

- `--max-examples` はHypothesisの探索設定です。境界ケース、縮小、再現確認を含めた総実行回数とは異なります。
- 評価回数には境界ケース・縮小・再現確認が含まれ、重複のない入力の個数ではありません。
- `--budget` は探索全体の時間予算です。進行中の1ケース、時間切れの逐次再確認、最後の反例再現確認は、予算を超えた後も各プロセスの実行時間制限まで動く場合があります。
- 時間予算を使い切って反例が見つからなければ `INCOMPLETE` / 終了コード2になり、成功とは扱いません。
- WA / REの縮小では最初の判定種別を維持します。TLE / OLEは保存と再現確認を行い、縮小しません。
- 参照解のRE / TLEは、解答のWAとは区別してエラーにします。
- 縮小は大域的に最小の反例を保証しません。seedのほか、ライブラリとソースのバージョンも結果に影響します。

生成器では、単純な `random` 呼び出しを `strategy()` の中に隠すより、Hypothesisの `st.integers` / `st.lists` / `@st.composite` で制約を表すと、縮小時にも構造を維持できます。木テンプレートは接続性・頂点数・辺数を維持しつつ、頂点のラベルも変化させます。

### 4. ログを見る・修正後に再現する

実行時に表示される `.ac/runs/<実行ID>/` を開きます。

| 保存先 | 内容 |
| --- | --- |
| `summary.json` | 結果、実行回数、seed、探索状態、評価速度と実行時間の内訳 |
| `environment.json` | コマンド、比較条件、バージョン、ソースのSHA-256 |
| `sources/` | 主要なPythonファイルと設定のスナップショット |
| `initial/` | 最初に発見した反例 |
| `failure/` | 縮小または探索後に再現確認した反例 |
| `failure/input.txt` | 入力 |
| `failure/expected.txt` / `actual.txt` | 期待値 / 解答の標準出力 |
| `failure/stderr.txt` | 解答の標準エラー、Pythonの例外 |
| `failure/oracle.stdout.txt` / `oracle.stderr.txt` | 参照解の出力 |
| `failure/result.json` | 判定、終了コード、実行時間、実行コマンド |

`<失敗ディレクトリー>` を実際に表示された `.../failure` のパスに置き換えてください。

```bash
 ac replay https://atcoder.jp/contests/abc485/tasks/abc485_c '<失敗ディレクトリー>'
 ac promote https://atcoder.jp/contests/abc485/tasks/abc485_c '<失敗ディレクトリー>' --name regression-001
 ac test https://atcoder.jp/contests/abc485/tasks/abc485_c --regression
```

`replay` は保存した入力・期待値を**現在の解答**で実行します。保存したソースに自動で戻す処理はありません。`promote` 後は `ac test --regression` に含まれます。

単独の入力も問題URLを指定して実行できます。

```bash
 ac run https://atcoder.jp/contests/abc485/tasks/abc485_c --input input.txt
```

`--input` / `--expected` / `--html` と、`replay` / `promote` の保存先パスは、コマンドを呼び出したディレクトリーから解決します。設定した解答・参照解のスクリプトは問題フォルダーを作業ディレクトリーとして実行します。

アプリ自身のログはLoguruで標準出力と `.ac/logs/ac.log` の両方に出し、日単位でローテーションします。問題フォルダーと `.ac/` はGit管理対象外です。

### 5. 時間・メモリが増える入力を探し、縮小して行単位で調べる

```bash
 ac bench https://atcoder.jp/contests/abc485/tasks/abc485_c
```

追加のフラグなしで、入力サイズと分布を変えて測定し、遅い入力・時間超過・メモリ超過を見つけると **Hypothesisによる縮小と行プロファイル**を自動で行います。通常の測定と縮小判定には元のプログラムを使い、プロファイルの計測負荷を混ぜません。参照解は実行せず、出力の正しさは検証しません。

`--sizes` を省略すると、`constraints.toml` の `[size] min` / `max` から**公式の下限・上限と、その間の10の累乗**を自動選択します。ABC485 Cの `2..300000` なら `2,10,100,1000,10000,100000,300000` です。差分テスト用の `[testing] max_size` はベンチマークや資源超過の縮小の上限に使いません。

サイズを手動指定する場合は `--sizes` が優先され、指定順を維持します。**公式のサイズ制約を超える指定は警告を表示して実行します。** 自動取り込みした生成器では、ベンチマーク時のサイズ上限・下限だけを緩め、配列の値域や文字列の文字種といった制約は引き続き検証します。通常の自動サイズ選択や `ac stress` は公式制約内に留まります。独自の生成器がサイズを検証する場合は、範囲外サイズを扱えるようにその生成器も調整してください。制約ファイルがない独自の生成器では `100,1000,10000` を使います。未設定の初期テンプレートや不正な制約ファイルはエラーになります。

```bash
 ac bench problems/abc485/abc485_c --sizes 1000,10000,100000,300000
 # Deliberately exceed ABC485 D's official N <= 300000 for load testing.
 ac bench https://atcoder.jp/contests/abc485/tasks/abc485_d --sizes 3000000 --pattern default --repeat 1
```

VS Codeの **AtCoder: Benchmark** も自動選択を使います。**AtCoder: Benchmark custom sizes** ではサイズを入力できます。

#### 既定で試す分布

自動取り込みした整数配列では `--pattern all` が既定です。値の種類数、偏り、同じ値の連続区間、並び順、境界値を変えます。

自動取り込みした文字列も同じ分布を使い、値を許可された文字に対応付けます。例えば `alphabet = "ABC"` の `palette` は `ABCABC...`、`constant` は `AAA...` です。`distinct` は `N` が文字の種類数以下のときに限ります。

| 分布 | 生成する入力 | 主に調べる性質 |
| --- | --- | --- |
| `default` | N−1個が同じ値、1個だけ異なる | 極端な偏り、長い同値区間 |
| `balanced` | 2種類をほぼ半数ずつ連続させる | 値ごとの件数に依存する反復処理 |
| `alternating` | 2種類を交互に配置 | 連続区間と隣接条件 |
| `blocks` | 約√N種類を長い区間に配置 | 中程度の種類数と長い区間の組合せ |
| `palette` | 可能な最大種類数を周期的に配置 | 種類ごとに持つ配列・辞書の増大 |
| `distinct` | 全要素が異なる配列をシャッフル | 種類数がNになる時間・メモリ負荷 |
| `sorted` / `reversed` | 最大種類数の昇順／降順配列 | 並び順に依存する処理 |
| `random` | 許容値域内の一様乱数 | 規則的な配置以外の入力 |
| `constant` / `constant_max` | 全要素が下限値／上限値 | 同値・境界値に依存する処理 |

制約に反する分布は使いません。例えば「2種類以上」が必要な問題では定数分布を除き、値域が狭ければ全要素が異なる分布を除きます。同じサイズで全く同じ入力になった分布は測定を共有し、CSVの `duplicate_of` に記録します。

**ある分布でRE / TLE / OLE / MLEになっても、他の分布の検査は続けます。** 失敗した分布については、それ以上のサイズを省略します。これらは典型的な負荷の軸を調べるための分布であり、任意のアルゴリズムの最悪入力を完全に網羅する保証ではありません。

特定の分布だけを確認することもできます。

```bash
 ac bench problems/abc485/abc485_c --pattern balanced
 ac bench problems/abc485/abc485_c --pattern distinct --sizes 1000,5000,10000
```

#### 検出条件とメモリ計測

既定の検出条件は次のとおりです。

| 症状 | 条件 |
| --- | --- |
| `slow` | 正常終了した測定の中央値が通常のタイムアウトの80%以上 |
| `timeout` | 通常のタイムアウトに到達 |
| `memory_limit` | 観測したRSSがメモリ上限を超過（既定512 MiB） |

例えば通常のタイムアウトが2秒なら、1.6秒以上の成功ケースも診断します。`--slow-seconds`、`--timeout`、`--memory-limit` で変更できます。

```bash
 ac bench problems/abc485/abc485_c --slow-seconds 1.0 --timeout 2 --memory-limit 1024
```

CSVには起動を含む時間の最小値・中央値・最大値と `max_rss_kib` を保存します。RSSは既存の [psutil](https://psutil.readthedocs.io/stable/) で解答プロセスと子プロセスを約10msごとに観測した最大値です。短い一時的なピークを見逃すことがあり、OSが記録する厳密な最高値ではありません。親であるacや他の実行のピークを解答のメモリに混ぜません。共有ページは複数のプロセスに重複計上される場合があります。

メモリ上限は観測後にプロセス群を停止する仕組みで、カーネルが割り当てそのものを拒否する隔離ではありません。急な割り当てでは設定値を超えてから停止する場合があります。`MemoryError` や `SIGKILL` という理由だけで、観測していないメモリ超過をMLEとは判定しません。必要ならDocker自体にもメモリ上限を設定してください。

`[run] memory_limit_mib = 512` と設定するか、`ac run` / `ac test` / `ac stress` / `ac replay` に `--memory-limit 512` を付けると、その解答プロセスにも同じ計測・上限を適用できます。stress では未指定でも解答に512 MiB、参照解にその4倍（既定2048 MiB）を適用します。参照解の時間は既定30秒です。個別に `--oracle-timeout 60 --oracle-memory-limit 1024` または `[run] oracle_timeout` / `oracle_memory_limit_mib` で変更できます。参照解の上限超過は ORACLE_MLE として入力を保存し、探索を停止します。RSSのサンプリングによる監視なので、急激な割り当てを完全には防げません。

#### Hypothesisによる資源超過の縮小

分布・症状ごとに最初に見つかった入力を保存し、[Hypothesis](https://hypothesis.readthedocs.io/en/latest/) でより小さな再現入力を探します。自動生成器では、まず元のseedと分布を保ってNを縮小し、次にN・値の種類数・値域・配置に関わるパラメーターを縮小します。巨大な配列の全要素を独立にdrawせず、少数のパラメーターから生成するため、差分テストの小規模上限を超える入力も扱えます。

判定には**通常実行を少なくとも2回**使い、候補を採用する前と最終確認で同じ症状の再現を調べます。メモリ超過を時間超過に置き換えたり、時間超過を単なる遅い成功に置き換えたりしません。時間計測は環境負荷で揺れるため、再現しない候補は採用せず、最終確認で揺れた結果には `unstable` を残します。

探索時間の既定値は **分布・症状ごとに30秒**です。`--shrink-budget 60` で変更できます。時間制限は実行の間で確認し、最終の再現確認に最大4回の通常実行が追加されることがあります。実行回数にも上限を設けています。時間切れ・中断でも元入力と、それまでに確認できた候補を残します。`minimization.json` の `state` / `confirmed` / `evaluations` で結果を確認してください。結果は戦略と予算内で確認できた最小候補であり、全ての有効入力に対する数学的な最小値の保証ではありません。

通常測定を終えてから診断するため、ある分布の縮小に時間がかかっても他の分布の測定を妨げません。既に診断対象になった分布・症状の後続サイズは、同じ代表入力の診断への参照を残します。

#### 自動の行プロファイルと保存物

縮小した再現入力（縮小できなければ元入力）を使い、既存の [line_profiler](https://kernprof.readthedocs.io/en/latest/) で**別プロセス**を実行します。提出ファイルを変更せず、トップレベルと同じファイル内の関数の各行を計測し、時間の長い上位5行を表示します。速い入力にはプロファイルを実行しません。

実行フォルダー `.ac/runs/<日時>-bench-<ID>/` に次を保存します。

| 保存先 | 内容 |
| --- | --- |
| `benchmark.csv` / `summary.json` | 通常実行のサイズ・分布・時間・RSS・省略理由・診断への参照 |
| `size-<N>-<分布>-<症状>/initial/input.txt` | 最初に見つかった入力 |
| 同フォルダーの `failure/input.txt` | 保存した再現候補（確定状況は `result.json`） |
| 同フォルダーの `minimization.json` | 縮小の状態、試行数、再現確認、予算 |
| 同フォルダーの `profile/line-profile.csv` | 行番号、実行回数、累積秒数、1回の平均、ソース行 |
| 同フォルダーの `profile/profile-status.json` | プロファイルの終了状態、途中結果かどうか、RSS |

保存した資源超過の入力は、期待出力を必要としない `ac run` で再実行できます。

```bash
 ac run problems/abc485/abc485_c --input /path/to/failure/input.txt --timeout 2 --memory-limit 512
```

`ac replay` / `ac promote` は期待出力のある正誤比較用の保存物に使います。

`default` 分布ではパスの分布名を省略します。`profile/input.txt` にはプロファイルで実際に使った入力を保存します。行の時間には呼び出した関数の時間も含まれるため、呼び出し元・呼び出し先の合計を単純に足し合わせないでください。CSVは**行ごとの時間**であり、行ごとのメモリ割り当て量ではありません。

プロファイルの制限は `--profile-timeout 10`（既定10秒）で、通常のタイムアウトと独立しています。時間・メモリの制限で中断できれば途中の計測も保存します。NumPy等のネイティブ処理は呼び出し元のPython行に時間が付きますが、ネイティブ処理がシグナルを処理できない場合や外側のガードで強制終了した場合は、途中結果が残らないことがあります。プロファイルはacと同じCPythonで直接起動するスクリプトが対象で、PyPy・外部ファイルの各行・子プロセス・別スレッドは対象外です。未対応の場合も通常測定と入力を保存します。

必要な場合だけ、診断を個別に省略できます。

```bash
 ac bench problems/abc485/abc485_c --no-shrink
 ac bench problems/abc485/abc485_c --no-profile
```

通常測定で失敗を検出した場合は終了コード1です。通常測定が成功しても、最終確認が不安定、またはプロファイルが未完了の場合は2です。予算内の縮小が完了したかどうかは終了コードだけで判断せず、`minimization.json` を確認してください。本番とCPU・インタープリター・起動コストが違うため、ローカルの数点の測定で本番のACを保証しません。

#### 手書きの生成器

従来の2引数 `benchmark_case(size, seed)` もそのまま使えます。その場合は既定分布だけを測り、分布全体を検査したとは表示しません。独自形式で自動診断を使うには、`benchmark_case(size, seed, pattern=...)` に加えて次のフックを定義します。

```python
# Return only patterns valid at this size.
def benchmark_patterns(size):
    return ("default", "balanced")

# Return a Hypothesis strategy over valid inputs up to max_size.
# Keep the ordinary serialize(case) compatible with the returned cases.
def benchmark_strategy(max_size, seed, *, pattern="default"):
    ...
```

`benchmark_strategy` がない場合、資源超過入力は保存しますが縮小済みとは表示しません。自動取り込みした整数配列・文字列・ラベル付き辺リスト・構造化モデルは全フックに対応しており、以前生成した整数配列の `cases.py` も束縛済みモデル経由で新機能を使えます。

## 入力コードの自動生成と追加ヘルパー

```bash
 ac template https://atcoder.jp/contests/abs/tasks/abc086_a
```

`oj-template` で生成した `main.py` と `generate.py` は `.ac/templates/<ID>/` に保存されます。既存の解答を置き換えず、自動実行もしません。生成コードの構文、入力形式、`TODO` の範囲を確認してから利用してください。上流の生成器には仮の範囲が入り、解析失敗時に巨大な配列を作るフォールバックもあるためです。

既存の `oj`、`oj-template`、`oj-prepare` も同じ環境内から直接利用できます。`oj-prepare` が作るフォルダーはこの環境の `cases.py` を自動生成しないため、統合ワークフローでは `ac prepare` を使います。

CYaRonとonlinejudge_randomの使用例は [`examples/generators/optional_helpers.py`](examples/generators/optional_helpers.py) にあります。

```bash
 python examples/generators/optional_helpers.py
```

追加ヘルパーを利用した入力は、`edge_cases()` / `benchmark_case()` に組み込めます。Hypothesisで構造を縮小したい入力は、`strategy()` で表現してください。各ライブラリをインストールしただけで、任意の生成器が縮小可能になるわけではありません。

## 実行設定と比較方法

`atcoder.toml` の例：

```toml
[problem]
url = "https://atcoder.jp/contests/abs/tasks/abc086_a"

[run]
solution = ["python", "main.py"]
oracle = ["python", "brute.py"]
timeout = 2.0
oracle_timeout = 30.0
output_limit = 1048576
comparison = "tokens"
atol = 1e-9
rtol = 1e-9

[stress]
examples = 200
seed = 0
```

- `python` / `python3` は、`ac` を実行しているPythonに解決します。PyPyなどを別途導入していれば `solution = ["pypy3", "main.py"]` も指定できます。
- `tokens`：空白で分割したトークンが完全一致するか比較します。既定値です。
- `exact`：読み込んだテキストを改行・空白も含めて比較します。
- `float`：数値を `math.isclose` 相当の相対・絶対誤差で比較し、文字列トークンは完全一致させます。NaN / 無限大は不合格にします。
- `output_limit` はstdoutとstderrを合わせたバイト数です。超過時はOLEとして停止します。
- 時間制限・出力制限・中断時には、通常の子プロセスを同じプロセスグループごと停止します。

複数の異なる正解を許す構築問題やインタラクティブ問題には、専用のチェッカーが別途必要です。ローカルのテキスト比較だけでは公式判定を再現できません。実行器は自分の解答をテストする用途で、敵対的なコードを隔離するサンドボックスではありません。

| 終了コード | 意味 |
| --- | --- |
| `0` | 指定した検証・処理が成功 |
| `1` | 解答のWA / RE / TLE / OLEを検出 |
| `2` | 設定・生成器・参照解・外部ツールのエラー、探索未完了、制約の未対応・未反映 |
| `130` | Ctrl+Cで中断 |

`ac submit` は委譲先のojの終了コードを返します。

## AtCoderへのログイン

`oj login https://atcoder.jp/` は、AtCoderのブラウザー認証との互換性に[既知の問題](https://github.com/online-judge-tools/oj/issues/934)があります。LinuxホストのFirefoxでログインし、そのAtCoderセッションだけをコンテナー内のojへ取り込めます。

1. **コンテナー外のFirefox** で [AtCoder](https://atcoder.jp/) にログインします。
2. Dev Containerまたは `docker compose up -d dev` で `dev` サービスを起動します。
3. **ホスト側** のリポジトリで次を実行します。

```bash
 python3 scripts/login_from_firefox.py
```

ホスト側にはPython 3.10以降とLoguruが必要です。uvがある場合は、プロジェクト全体の依存関係をインストールせずに次でも実行できます。

```bash
 uv run --script scripts/login_from_firefox.py
```

通常版・Snap版のFirefoxプロファイルを自動検出します。複数のプロファイルにAtCoderセッションがある場合は、使用するプロファイルのディレクトリーまたは `cookies.sqlite` を明示してください。

```bash
 python3 scripts/login_from_firefox.py --profile /path/to/firefox/profile
```

Firefoxは起動したままで利用できます。専用の一時コピーからAtCoderの `REVEL_SESSION` だけを取り出し、標準入力経由でコンテナーに渡します。セッションの値をコマンド引数・ログ・Git管理ファイルには保存しません。Firefox Containersで分離されたセッションは自動取り込みの対象外なので、通常のFirefoxタブでログインしてください。

新しいセッションは `oj login --check` で検証してから保存します。認証できない場合は既存のCookieファイルを保持します。他サービスのCookieも保持します。処理ログはホスト側の標準出力と `.ac/logs/oj-login.log` に出力します。

コンテナー内の `oj`、`oj-template`、`oj-prepare` は同じojのCookieファイルを標準で利用します。`ac download`、`ac submit`、`ac template` もこれらの認証を引き継ぎます。`ac constraints` と `ac prepare` の問題文・AHC公式ツールZIPの取得も共通HTTP処理で同じCookieを読み込みます。Cookieは対象の公式HTTPSホストに対して有効なものだけを送信し、`atcoder.jp` 専用（host-only）のCookieを `img.atcoder.jp` に転送しません。独自HTTP取得ではリダイレクトを追跡せず、Cookieファイルを書き換えません。Cookieがなければ公開ページは取得できます。コンテスト開催中の404はURLの誤りだけでなく、問題の公開状況・参加登録・認証も確認してください。

```bash
 oj login --check https://atcoder.jp/
```

認証はコンテナー内の `/home/atcoder/.local/share/online-judge-tools/cookie.jar` に所有者だけが読める権限で保存し、既存の `atcoder-home` ボリュームで保持します。通常のコンテナー再作成・Rebuildでは再取り込みは不要です。セッションが失効した場合はFirefoxで再ログインして、ホスト側の取り込みコマンドを再実行してください。

## AtCoderへの提出

`main.py` は標準ライブラリだけで動くテンプレートです。HypothesisやCYaRonなどはローカル検証側で使い、提出ファイルには持ち込みません。

ログイン済みのoj環境なら、次で提出できます。

```bash
 ac submit https://atcoder.jp/contests/abs/tasks/abc086_a --language '<AtCoderの言語ID>'
```

ojの対話的な確認を残しており、自動承認はしません。言語IDはAtCoderの現在の言語一覧に合わせて指定してください。認証や提出に関する対話は、資格情報を保存しないよう実行ログには取り込みません。

サンプル取得が使えてもログイン済みとは限りません。認証できない場合は、上記のFirefoxセッション取り込みと `oj login --check` で確認してください。認証チェックでは実際の提出を行いません。

## コンテスト中の利用について

このコードはAI支援で作成しています。[AtCoderの公式英語ルール（20261014版）](https://info.atcoder.jp/entry/llm-rules-en)では、非生成AIのツールによるサンプル保存・入出力コード生成は対象外とされます。一方、事前にAIで作成したコードを競技中にコピーして使う場合は、**競技開始前のWeb公開と出典URLの明記**が条件になります。

そのため、提出用テンプレートにはこの公開リポジトリのURLを入れています。コピー時にも残してください。競技中のAIによる問題固有の生成・修正まで許可するものではなく、参加する競技の最新ルールに従ってください。過去問練習にはこの競技中の制限は適用されません。

## 開発・検証

```bash
 uv sync --frozen
 uv run --frozen ruff check .
 uv run --frozen ruff format --check .
 uv run --frozen pytest
```

CIではAtCoderと同じCPython 3.13.7、Docker Compose、実際の子プロセスによる異常系、意図的なWAの検出・縮小を確認します。外部サイトに依存するダウンロードと実際の提出はCIで実行しません。

依存関係は `uv.lock` に固定しています。古いojの `distutils` 依存がPython 3.12以降でも起動するよう、互換性を提供するsetuptoolsも明示的に固定しています。

- [online-judge-tools](https://github.com/online-judge-tools/oj)
- [online-judge-template-generator](https://github.com/online-judge-tools/template-generator)
- [SymPy LaTeX parsing](https://docs.sympy.org/latest/modules/parsing.html)
- [Hypothesis](https://hypothesis.readthedocs.io/en/latest/)
- [CYaRon](https://github.com/luogu-dev/cyaron)

ライセンスは既存の [Apache License 2.0](LICENSE) を継続しています。
