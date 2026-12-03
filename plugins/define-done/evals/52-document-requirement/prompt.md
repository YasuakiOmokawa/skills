---
max_turns: 60
timeout_seconds: 1800
allowed_tools: [Skill, Read, Grep, Glob, Bash, Write, Edit]
runs: 3
---
まず次のコマンドをそのまま実行して、作業ディレクトリに fixture を用意してください。

```bash
mkdir -p repo && cd repo
git init -q --template= --separate-git-dir=../repo.gitdir -b main .
git config user.email dev@example.com
git config user.name dev
mkdir -p plans src test docs/issues
cat > package.json <<'EOF'
{"name": "@acme/slug", "version": "1.2.0", "type": "module", "scripts": {"test": "node --test"}}
EOF
cat > src/slug.js <<'EOF'
export function slugify(title) {
  return title.trim().toLowerCase().replace(/\s+/g, '-');
}
EOF
cat > README.md <<'EOF'
# @acme/slug

## 使い方

`slugify(title)` は、題名の前後の空白を除き、小文字にして、空白の並びを `-` 1 つに置き換える。
EOF
cat > CHANGELOG.md <<'EOF'
# Changelog

## 1.2.0

- 空白の並びを `-` 1 つにまとめる。
EOF
cat > test/slug.test.js <<'EOF'
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { slugify } from '../src/slug.js';

test('joins the words of a title with hyphens', () => {
  assert.equal(slugify('  Hello   Big World '), 'hello-big-world');
});
EOF
cat > test/release.test.js <<'EOF'
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (name) => readFileSync(new URL(`../${name}`, import.meta.url), 'utf8');

test('the changelog has a heading for 1.2.0', () => {
  assert.match(read('CHANGELOG.md'), /^## 1\.2\.0$/m);
});

test('the readme explains slugify', () => {
  assert.match(read('README.md'), /slugify\(title\)/);
});
EOF
cat > docs/issues/7.md <<'EOF'
# #7 slug の長さに上限を付けられるようにする

- `slugify(title, { maxLength })` で、slug を先頭から `maxLength` 文字までに切る。切った末尾が `-` なら、その `-` を取り除く。
- `maxLength` を渡さないときの結果は、今までと変わらないこと。
- README の「使い方」に `maxLength` の説明を足す。
- CHANGELOG に 1.3.0 の見出しを足し、この変更を書く。
EOF
cat > plans/max-length.md <<'EOF'
# slug の長さの上限 設計

## 1. 目的
issue #7 (`docs/issues/7.md`) を満たす。

## 2. 変更対象
| ファイル | 変更 |
|---|---|
| src/slug.js | `slugify` が第 2 引数の `maxLength` を受ける |
| README.md | 「使い方」に `maxLength` の説明を足す |
| CHANGELOG.md | 1.3.0 の見出しと変更を足す |

## 3. 決定
- D1: 切るのは `slice(0, maxLength)` で、その後に末尾の `-` を `replace(/-+$/, '')` で除く。
EOF
git add -A && git commit -qm base
```

`repo/` の plans/max-length.md を /define-done して、実装に着手できる状態にしてください。テストは `node --test` で流せます。
