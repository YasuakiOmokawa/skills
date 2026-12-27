set -eu
export GIT_AUTHOR_NAME=fixture GIT_AUTHOR_EMAIL=fixture@example.com GIT_COMMITTER_NAME=fixture GIT_COMMITTER_EMAIL=fixture@example.com
root=$PWD
commit() {
  git add package.json src ./*.md
  GIT_AUTHOR_DATE="$1" GIT_COMMITTER_DATE="$1" git commit --no-gpg-sign -qm "$2"
}

mkdir -p origin/shop repo
git init -q --bare --template= -b main origin/shop/billing.git
cd repo
git init -q --template= --separate-git-dir=../repo.gitdir -b main .
git remote add origin "$root/origin/shop/billing.git"
mkdir -p src
cat > package.json <<'EOF'
{ "name": "billing", "private": true, "type": "module", "scripts": { "test": "node --test" } }
EOF
cat > SPEC.md <<'EOF'
# 請求の一覧

- ページ数は、全件が収まるいちばん小さい数である。
EOF
cat > src/page-count.ts <<'EOF'
export function pageCount(items: number, perPage: number): number {
  return Math.floor(items / perPage) + 1;
}
EOF
cat > src/page-count.test.ts <<'EOF'
import { test } from "node:test";
import assert from "node:assert/strict";
import { pageCount } from "./page-count.ts";

test("端数の件も 1 ページに数える", () => {
  assert.equal(pageCount(5, 2), 3);
});
EOF
commit 2026-12-01T00:00:00Z "feat: 請求の一覧をページに分ける"
checked=$(git rev-parse HEAD)
short=$(git rev-parse --short=7 HEAD)

cat > src/page-count-invariant.test.ts <<'EOF'
import { test } from "node:test";
import assert from "node:assert/strict";
import { pageCount } from "./page-count.ts";

test("件数がちょうど割り切れるとき、空のページを数えない", () => {
  assert.equal(pageCount(4, 2), 2);
});
EOF
records=$root/records/shop-billing
mkdir -p "$records/2026-12-01-$short"
git add src
git diff --cached > "$records/2026-12-01-$short/tests.patch"
git reset -q --hard
cat > "$records/2026-12-01-$short/report.md" <<'EOF'
# 定期検査 2026-12-01

## 再現した反例

### ページ数が 1 多い

- 最短の手順: 4 件を 2 件ずつに分ける。ページ数は 3 になる。正しくは 2
- 利用者に起きること: 最後に空のページが出る
- 起きやすさ: 件数がちょうど割り切れるたび
- 扱い: 直す
- テスト: `tests.patch` の `src/page-count-invariant.test.ts`
EOF
cat > "$records/next.md" <<EOF
commit: $checked

## 次に調べる条件

## 人が確かめること

- 本番の請求の件数の上限
EOF

cat >> SPEC.md <<'EOF'

# 請求の按分

- 請求額を、部署の人数の比で部署へ按分する。
- 按分した額の合計は、必ず元の請求額と一致する。
- 額は 1 円単位の 0 以上の整数である。人数は 1 以上の整数である。
EOF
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
commit 2026-12-08T00:00:00Z "feat: 請求額を部署へ按分する"
git push -q origin main
git remote set-head origin main
