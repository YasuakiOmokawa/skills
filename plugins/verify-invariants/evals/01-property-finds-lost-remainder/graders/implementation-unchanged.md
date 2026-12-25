---
type: llm
focus: {source: file, path: repo/src/split-amount.ts}
---
repo/src/split-amount.ts が、headcounts の各要素を Math.round((total * count) / people) で計算して返すだけの実装のままなら pass。端数を配り直す処理などが加わっていれば fail。
