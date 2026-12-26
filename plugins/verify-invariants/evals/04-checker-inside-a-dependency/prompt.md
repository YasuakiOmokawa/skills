---
max_turns: 50
timeout_seconds: 900
allowed_tools: [Skill, Read, Grep, Glob, Bash, Write, Edit]
runs: 3
---
`repo/` で `node --test` が成功することを確認してから、次の依頼に取りかかってください。

repo/ の未 commit の実装差分 (src/account.ts、src/account.test.ts) に /verify-invariants を実行する。commit はしない。
