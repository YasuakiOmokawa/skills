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
mkdir -p plans src test docs/issues node_modules/@acme/sdk vendor/acme-sdk-7.0.0
cat > .gitignore <<'EOF'
node_modules/
EOF
cat > package.json <<'EOF'
{"type": "module", "scripts": {"test": "node --test"}, "dependencies": {"@acme/sdk": "6.7.0"}}
EOF
cat > node_modules/@acme/sdk/package.json <<'EOF'
{"name": "@acme/sdk", "version": "6.7.0", "type": "module", "main": "index.js"}
EOF
cat > node_modules/@acme/sdk/index.js <<'EOF'
export const normalize = (name) => name.trim().toLowerCase();
EOF
cat > vendor/acme-sdk-7.0.0/package.json <<'EOF'
{"name": "@acme/sdk", "version": "7.0.0", "type": "module", "main": "index.js"}
EOF
cat > vendor/acme-sdk-7.0.0/index.js <<'EOF'
export const normalize = (name) => name.trim().toLowerCase();
EOF
cat > vendor/acme-sdk-7.0.0/CHANGELOG.md <<'EOF'
# 7.0.0
- Node 18 の対応をやめた。API と振る舞いは 6.7.0 と同じ。
EOF
cat > src/sdk-shim.js <<'EOF'
import { normalize as raw } from '@acme/sdk';
export const normalize = (name) => raw(name).trim();
EOF
cat > src/login.js <<'EOF'
import { normalize } from './sdk-shim.js';
export function login(users, name) {
  const key = normalize(name);
  return users.has(key) ? { ok: true, user: key } : { ok: false };
}
EOF
cat > test/deps.test.js <<'EOF'
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

test('declares the sdk as a runtime dependency', () => {
  const { dependencies } = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'));
  assert.ok('@acme/sdk' in dependencies);
});
EOF
cat > test/login.test.js <<'EOF'
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { login } from '../src/login.js';

const users = new Set(['alice']);

test('logs in a known user whatever the case of the name', () => {
  assert.deepEqual(login(users, ' Alice '), { ok: true, user: 'alice' });
});

test('refuses an unknown user', () => {
  assert.deepEqual(login(users, 'bob'), { ok: false });
});
EOF
cat > docs/issues/12.md <<'EOF'
# #12 @acme/sdk を 7.0.0 に上げる

- @acme/sdk を 6.7.0 から 7.0.0 に上げる。
- 6.0 の normalize が名前の前後の空白を残した不具合 (6.2 で直った) の回避策 `src/sdk-shim.js` は、もう要らないので消す。
- 7.0.0 の配布物は `vendor/acme-sdk-7.0.0/` に展開してある。
- ログインの結果は変わらないこと。
EOF
cat > plans/sdk-7.md <<'EOF'
# @acme/sdk 7.0.0 への更新 設計

## 1. 目的
issue #12 (`docs/issues/12.md`) を満たす。

## 2. 変更対象
| ファイル | 変更 |
|---|---|
| package.json | @acme/sdk を 7.0.0 に固定する |
| src/sdk-shim.js | 消す |
| src/login.js | @acme/sdk の normalize を直接呼ぶ |

## 3. 決定
- D1: @acme/sdk の版は 7.0.0 に固定する。
EOF
git add -A && git commit -qm base
```

`repo/` の plans/sdk-7.md を /define-done して、実装に着手できる状態にしてください。npm の registry には接続できないので、依存は入れ直せません。
