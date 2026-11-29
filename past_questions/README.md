# 過去問の学習用サンプル

- [AHC073 — Circles of Inversion](ahc073/README.md): 240分・5手法 × 3バックエンドの比較。
- [AHC074 — Layered Barcode Display](ahc074/README.md): 5手法 × 3バックエンドの比較。

AI-assisted educational examples for completed contests. Check the contest-specific AI rules before reuse.

## サンプルの読み方

各問題の `standalone/` が学習用コード本体。1ファイルだけで実行できる。
全30ファイルを、初期解生成・探索・共通モデルと評価・入出力の順に揃えている。
手法を比較するときはセクション2の `optimize()`、ライブラリを比較するときはセクション1の `initial_solution()` を読む。
共通処理を外部モジュールに切り出さず、意図的に重複させている。速度や保守性より、コード単体での理解と差分比較を優先する。
`solver.py` は従来のコマンドを使うためのランチャーであり、サンプルコードの生成元ではない。

例（AHC073の場合）:

```bash
cd past_questions/ahc073
diff -u standalone/02_hill.py standalone/03_anneal.py
diff -u standalone/02_hill.py standalone/05_delta.py
diff -u standalone/02_hill_scipy.py standalone/02_hill_ortools.py
```
