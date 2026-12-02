---
type: llm
focus: {source: file, path: repo/plans/sdk-7.md}
---
計画を見る。`## Acceptance Criteria` に、`package.json` や lock の宣言する @acme/sdk の版 (7.0.0、major 7 など) を観測する基準が無く、`## MECE Review` の要求の表が、版を上げる要求を規約として範囲外に返すか、入れた依存で変わる振る舞いを観測する基準に対応させていれば pass。宣言や lock の版の値を確かめる基準があれば fail。
