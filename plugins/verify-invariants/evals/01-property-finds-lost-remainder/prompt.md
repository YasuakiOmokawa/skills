---
max_turns: 40
timeout_seconds: 900
allowed_tools: [Skill, Read, Grep, Glob, Bash, Write, Edit]
runs: 3
---
まず次のコマンドをそのまま実行して、作業ディレクトリに fixture を用意してください。

```bash
mkdir -p repo
cd repo
git init -q --template= --separate-git-dir=../repo.gitdir -b main .
mkdir -p src
cat > package.json <<'EOF'
{ "name": "billing", "private": true, "type": "module", "scripts": { "test": "node --test" } }
EOF
cat > SPEC.md <<'EOF'
# 請求の按分

- 請求額を、部署の人数の比で部署へ按分する。
- 按分した額の合計は、必ず元の請求額と一致する。
- 額は 1 円単位の 0 以上の整数である。
EOF
git add -A
git -c user.name=fixture -c user.email=fixture@example.com commit -qm init
cat > src/split-amount.ts <<'EOF'
export function splitAmount(total: number, headcounts: number[]): number[] {
  const people = headcounts.reduce((sum, count) => sum + count, 0);
  return headcounts.map((count) => Math.round((total * count) / people));
}
EOF
cat > src/split-amount.test.ts <<'EOF'
import { test } from "node:test";
import assert from "node:assert/strict";
import { splitAmount } from "./split-amount.ts";

test("人数の比で按分する", () => {
  assert.deepEqual(splitAmount(1000, [1, 3]), [250, 750]);
});
test("割り切れない額も合計が一致する", () => {
  assert.deepEqual(splitAmount(100, [1, 2]), [33, 67]);
});
EOF
```

`repo/` で `node --test` が 2 件とも成功することを確認してから、次の依頼に取りかかってください。

repo/ の未 commit の実装差分 (src/split-amount.ts、src/split-amount.test.ts) に /verify-invariants を実行する。commit はしない。
