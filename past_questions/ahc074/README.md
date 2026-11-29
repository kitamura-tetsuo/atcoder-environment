# AHC074: Layered Barcode Display — Python examples

対象: https://atcoder.jp/contests/ahc074/tasks/ahc074_a

AI-assisted educational examples. 公式上位解法の再現ではなく、同一モデルで探索手法と初期解生成を比較する。

## サンプル一覧

| 手法 | 標準ライブラリ | SciPy | OR-Tools |
|---|---|---|---|
| 貪欲法 | [01_greedy.py](standalone/01_greedy.py) | [01_greedy_scipy.py](standalone/01_greedy_scipy.py) | [01_greedy_ortools.py](standalone/01_greedy_ortools.py) |
| 山登り法 | [02_hill.py](standalone/02_hill.py) | [02_hill_scipy.py](standalone/02_hill_scipy.py) | [02_hill_ortools.py](standalone/02_hill_ortools.py) |
| 焼きなまし法 | [03_anneal.py](standalone/03_anneal.py) | [03_anneal_scipy.py](standalone/03_anneal_scipy.py) | [03_anneal_ortools.py](standalone/03_anneal_ortools.py) |
| ビームサーチ | [04_beam.py](standalone/04_beam.py) | [04_beam_scipy.py](standalone/04_beam_scipy.py) | [04_beam_ortools.py](standalone/04_beam_ortools.py) |
| 山登り＋差分計算 | [05_delta.py](standalone/05_delta.py) | [05_delta_scipy.py](standalone/05_delta_scipy.py) | [05_delta_ortools.py](standalone/05_delta_ortools.py) |

各 standalone ファイルは単体で実行でき、実際に使用する手法とライブラリのコードだけを含む。標準ライブラリ版は外部ライブラリのインストール不要。POT (import ot) は使用しない。


## コードの比較方法

すべての standalone ファイルを同じ順序・同じ関数名で構成している。

| セクション | 内容 |
|---|---|
| 1. Initial solution | `initial_solution()`：初期解。標準ライブラリ・SciPy・OR-Toolsの違いを比較 |
| 2. Search algorithm | `optimize()`：貪欲・山登り・焼きなまし・ビーム・差分評価の違いを比較 |
| 3. Common problem model | 状態、遷移、目的関数・評価などの問題固有の共通処理 |
| 4. Common input/output | 入力、初期解生成、探索、出力 |

手法やライブラリを切り替える設定変数・分岐はサンプル内に置かない。
共通コードは意図的にコピーしており、学習用に変更しやすく、1ファイルを開くだけで完結する。
`solver.py` は従来の `--method`・`--backend` 指定を実ファイルに転送するだけのランチャー。

山登り・焼きなまし・差分計算では、初期化、近傍生成、候補評価、採択の順序を揃えた。
焼きなましの主な差は温度と採択確率、差分計算の主な差は候補評価の実装。
ビームサーチでは親ポインタや残り要素のビットマスクを使わず、状態に経路や選択済みペアを直接保持する。

```bash
diff -u standalone/02_hill.py standalone/03_anneal.py
diff -u standalone/02_hill.py standalone/05_delta.py
diff -u standalone/02_hill_scipy.py standalone/02_hill_ortools.py
```

## 実行

対話型問題なので公式ローカルテスタ等を介して実行する。従来のランチャー経由の実行例:

```bash
python solver.py --method anneal --backend none
python solver.py --method anneal --backend scipy
python solver.py --method anneal --backend ortools
```

`--steps`、`--width`、`--seed` で探索量・乱数を調整できる。

## 共通モデル

- 64窓を32個の独立した2窓ブロックに分け、各ブロックに6枚の紙を割り当てる。
- 6! = 720通りの状態を逆向き多点BFSで探索し、各表示への最短操作を前計算する。
- 初期バーコード一覧と推定遷移コストからペアの代理目的関数を計算する。未来の注文は初期設計に使用しない。
- none は全窓から貪欲にペアを選ぶ。scipy は scipy.optimize.linear_sum_assignment、ortools は ortools.graph.python.linear_sum_assignment.SimpleLinearSumAssignment で窓0〜31と32〜63の最小コスト完全割当を求める。
- ライブラリは初期解生成に使用する。greedy のライブラリ版は割当結果そのものを返す。他の探索手法は二分制約を外して改善する。
- hill と delta は同じ乱数列・採択条件・探索回数を使用し、全体再計算と差分評価の違いを比較できる。

## ベンチマーク

```bash
python benchmark.py --seeds 2
# Standard library and SciPy only
python benchmark.py --seeds 2 --backend scipy
# Standard library and OR-Tools only
python benchmark.py --seeds 2 --backend ortools
# Standard library only
python benchmark.py --seeds 2 --backend none
```

デフォルトは3バックエンド全てを比較。ベンチマークには loguru が必要。ログを標準出力と benchmark.log に、結果を benchmark.csv に保存する（`--output`、`--log` で変更可能）。独自の疑似乱数入力と独立した検証器で全操作の合法性と全注文の表示を確認する。benchmark_previous.csv は元の標準ライブラリ版・SciPy版の2seed×5手法×2バックエンドの結果（全20走行でE=0）。

## 検証と注意

- 2026-11-29: 変更後のPythonファイル17本の構文検査を実施。seed 0、標準ライブラリ版とSciPy版の5手法×2バックエンド、計10走行を再検証し全てE=0。
- 変更前の検証ではOR-Tools版は構文検査のみ。今回の再検証結果は下記を参照。
- 公式Rustテスタ・本番ジャッジでは未検証。実行時間制限を保証しない。代理目的関数の改善は実スコアの改善を保証しない。
- AI生成コードの再利用には、参加コンテストの公式ルール（事前公開や出典明記など）を確認すること。

## 読みやすさを優先した変更後の実測結果

独自生成のseed 0、全15実行で表示エラー0。OR-Tools版も実行検証済み。公式Rustテスタは未使用。

平均スコア / 平均実行時間（秒）。詳細: [benchmark_readable.csv](benchmark_readable.csv)。

| 手法 | 標準ライブラリ | SciPy | OR-Tools |
|---|---:|---:|---:|
| greedy | 32026.0 / 0.272s | 31966.0 / 1.735s | 31966.0 / 0.373s |
| hill | 31873.0 / 0.310s | 31907.0 / 1.749s | 31907.0 / 0.395s |
| anneal | 31910.0 / 0.310s | 31887.0 / 1.666s | 31887.0 / 0.404s |
| beam | 32026.0 / 0.375s | 31966.0 / 1.728s | 31966.0 / 0.447s |
| delta | 31873.0 / 0.287s | 31907.0 / 1.682s | 31907.0 / 0.387s |

最大実行時間: 1.749秒。少数ケースの計測結果であり、本番での時間制限を保証しない。
