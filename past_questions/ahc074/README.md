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

各 standalone ファイルは単体で実行でき、デフォルト手法とバックエンドが設定済み。標準ライブラリ版は外部ライブラリのインストール不要。POT (import ot) は使用しない。

## 実行

対話型問題なので公式ローカルテスタ等を介して実行する。共通ソルバーの切り替え例:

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

デフォルトは3バックエンド全てを比較。ベンチマークには loguru が必要。ログを標準出力と benchmark.log に、結果を benchmark.csv に保存する。独自の疑似乱数入力と独立した検証器で全操作の合法性と全注文の表示を確認する。benchmark_previous.csv は元の標準ライブラリ版・SciPy版の2seed×5手法×2バックエンドの結果（全20走行でE=0）。

## 検証と注意

- 2026-11-29: 変更後のPythonファイル17本の構文検査を実施。seed 0、標準ライブラリ版とSciPy版の5手法×2バックエンド、計10走行を再検証し全てE=0。
- OR-Tools は今回のローカル検証環境に未インストールのため、実行未検証（構文検査のみ）。
- 公式Rustテスタ・本番ジャッジでは未検証。実行時間制限を保証しない。代理目的関数の改善は実スコアの改善を保証しない。
- AI生成コードの再利用には、参加コンテストの公式ルール（事前公開や出典明記など）を確認すること。
