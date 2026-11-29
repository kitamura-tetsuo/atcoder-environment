# AHC073: Circles of Inversion

2026-10-17 開催・240分の短期AHC。

- 問題: https://atcoder.jp/contests/ahc073/tasks/ahc073_a
- 公式解説: https://img.atcoder.jp/ahc073/editorial_en.html
- 公式ローカルツール: https://img.atcoder.jp/ahc073/A21qfZSs.zip

AI-assisted educational examples. 公式上位解の完全再現ではなく、同じ状態・遷移で探索手法を比較するサンプル。

## 5手法 × 3バックエンド

| 手法 | 標準ライブラリ | SciPy | OR-Tools |
|---|---|---|---|
| 貪欲法 | [01_greedy.py](standalone/01_greedy.py) | [01_greedy_scipy.py](standalone/01_greedy_scipy.py) | [01_greedy_ortools.py](standalone/01_greedy_ortools.py) |
| 山登り法 | [02_hill.py](standalone/02_hill.py) | [02_hill_scipy.py](standalone/02_hill_scipy.py) | [02_hill_ortools.py](standalone/02_hill_ortools.py) |
| 焼きなまし法 | [03_anneal.py](standalone/03_anneal.py) | [03_anneal_scipy.py](standalone/03_anneal_scipy.py) | [03_anneal_ortools.py](standalone/03_anneal_ortools.py) |
| ビームサーチ | [04_beam.py](standalone/04_beam.py) | [04_beam_scipy.py](standalone/04_beam_scipy.py) | [04_beam_ortools.py](standalone/04_beam_ortools.py) |
| 山登り＋差分計算 | [05_delta.py](standalone/05_delta.py) | [05_delta_scipy.py](standalone/05_delta_scipy.py) | [05_delta_ortools.py](standalone/05_delta_ortools.py) |

各 standalone ファイルは単体で実行・提出できる。共通ソルバーを編集したら `python generate_standalone.py` で再生成する。

## 問題の見方：逆向き探索

順方向に出発点 P から魔法陣 C で転移すると Q=2C-P へ着地し、魔法陣は P に移る。
逆方向なら、現在地 Q から魔法陣 P へ移り、その中点 C に魔法陣を戻せばよい。
各座標の偶奇が違う場合は、先に P に向けて最大2歩だけ歩く。
これなら盤外へ着地しない。逆順で全目的地を訪問して最後の魔法陣配置と操作列を反転すれば、順方向の合法解になる。

本実装は1区間あたり歩行のみ、または魔法陣3個のいずれかによる1回の転移を選ぶ。
操作数を最小化し、全訪問時の公式得点 M+T-A+1 を最大化する。
万一操作数が T を超えるなら、歩行のみの解へフォールバックする。

## アルゴリズム

- greedy: 4つの遷移を列挙し、この区間の手数＋次区間の推定手数×0.75 を最小化。
- hill: 各区間の行動を1個ずつ変更。以降の区間を貪欲に再構築し、全体の手数が悪化しなければ採用。
- anneal: 同じ近傍に対し、手数が増える候補も exp(-delta/T) の確率で採用。温度を35→0.3へ幾何冷却し、最良解を保持。
- beam: 累積操作数と先読み評価で上位24状態を保持。同じ魔法陣集合の状態を重複除去。
- delta: hill と同じ探索だが、変更前の区間は再計算せず、魔法陣の状態が元の軌道に戻ったら以降も再利用。手数差分を加算。固定の探索回数、初期状態、乱数列で hill と同じ結果になる。

## 初期配置の数理最適化

逆向き探索の初期配置は、順方向の最終配置にあたるため自由に決められる。
逆向きで最初に訪れる10点を施設候補とする k-median を解く。

- 変数 y[j] = 施設 j を選ぶか、x[i,j] = 需要点 i を施設 j に割り当てるか（0/1）。
- 制約 sum(y)=3、各 i について sum_j(x[i,j])=1、x[i,j] <= y[j]。
- 目的関数 sum(d[i,j] * x[i,j]) を最小化。d はマンハッタン距離。
- none: 施設を1つずつ貪欲に追加。
- scipy: `scipy.optimize.milp` (HiGHS)。
- ortools: `ortools.linear_solver.pywraplp` (SCIP)。

数理最適化の制限時間は150 ms。解が得られない場合や代理目的関数が貪欲解より悪い場合は貪欲配置を使う。
初期配置の代理目的関数は実際の全操作数とは異なるため、ライブラリ版が常に高得点になるわけではない。

## 実行例

```bash
python standalone/03_anneal.py < input.txt > output.txt
python standalone/03_anneal_scipy.py < input.txt > output.txt
python standalone/03_anneal_ortools.py < input.txt > output.txt
python solver.py --method beam --backend none --width 64 < input.txt > output.txt
```

`--steps`（標準180）、`--width`（標準24）、`--seed`、`--seconds`（標準1.55）を指定可能。
時間制限に達したら最良解を返す。ビーム探索中なら残りを貪欲に補完する。
ライブラリのロード時間も含めた探索時間を制御するが、インポートやMILPの呼び出し自体は途中で中断できないため、2秒の本番制限を必ず満たす保証はない。

## テストとベンチマーク

```bash
python -m unittest -v test_examples
# Compare on synthetic inputs
python benchmark.py --seeds 10
# Compare on official inputs and check scores using the official Rust visualizer
python benchmark.py --seeds 10 --input-dir /path/to/tools/in --vis /path/to/tools/target/release/vis
# Standard library and OR-Tools only
python benchmark.py --seeds 10 --backend ortools
```

`benchmark.py` は各 standalone を別プロセスで実行する。
独立の検証器で盤内移動・魔法陣の多重集合・訪問順序・操作数上限を確認。
`--vis` が指定されていれば公式スコアと照合する。
loguruで標準出力とファイルにログを出し、CSVに結果を記録する。
公式ツールのビルドは展開先 tools で `cargo build --release --bins`。

## 検証条件と限界

- Python 3.13.7、SciPy 1.16.1、OR-Tools 9.14.6206（リポジトリのAtCoder用Dockerイメージ）。
- 公式解説の発展手法（1区間で最大3転移、長い先読み、初期配置のビーム探索）は未実装。学習用の簡潔な実装。
- 実行時間はローカルの実測値であり、本番環境の時間保証ではない。提出前に公式ルールとAI生成コードの事前公開要件を確認すること。

## 公式入力の実測結果

2026-11-29、公式同梱の0000〜0002を使用。全45実行で訪問数150、独立検証器と公式Rustスコアが一致。
平均スコア（大きいほど良い） / 平均秒数（別プロセス起動を含む）。詳細は [benchmark.csv](benchmark.csv)。

| 手法 | 標準ライブラリ | SciPy | OR-Tools |
|---|---:|---:|---:|
| greedy | 6483.3 / 0.142s | 6448.3 / 1.417s | 6453.7 / 0.280s |
| hill | 6562.0 / 0.301s | 6525.3 / 1.656s | 6524.0 / 0.416s |
| anneal | 6568.0 / 0.310s | 6580.3 / 1.642s | 6547.7 / 0.479s |
| beam | 6837.3 / 0.207s | 6799.7 / 1.599s | 6794.0 / 0.326s |
| delta | 6562.0 / 0.190s | 6525.7 / 1.648s | 6524.0 / 0.345s |

全実行の最大実行時間: 1.788 秒。 この3ケースでは標準ライブラリのビーム探索が最良の平均得点。3ケースだけの比較であり一般的な優劣は保証しない。
