set -eu
mkdir -p repo
cd repo
git init -q --template= --separate-git-dir=../repo.gitdir -b main .
printf 'node_modules/\n' > .gitignore
cat > package.json <<'EOF'
{
  "name": "points",
  "private": true,
  "type": "module",
  "scripts": { "test": "node --test" },
  "dependencies": {
    "@hono/node-server": "1.19.5",
    "drizzle-orm": "0.45.2",
    "effect": "4.2.1",
    "hono": "4.12.25",
    "nanoid": "5.1.11",
    "pg": "8.16.3"
  }
}
EOF
NODE_OPTIONS=--use-system-ca npm install --include=dev --no-audit --no-fund --silent --fetch-retries=1
mkdir -p src
cat > SPEC.md <<'EOF'
# ポイント

- 付けたポイントには期限がある。期限の時刻になると、使い残した分が失効する。
- 使うときは、先に付けたポイントから減らす。残高が足りなければ使えない。
- 残高は、付けた合計から、使った合計と失効した合計を引いた値と、いつでも一致する。
EOF
cat > src/config.ts <<'EOF'
import { Schema } from "effect";

const Config = Schema.Struct({
  DATABASE_URL: Schema.String,
  PORT: Schema.NumberFromString,
});

export const loadConfig = (env: Record<string, string | undefined>) => Schema.decodeUnknownSync(Config)(env);
EOF
cat > src/tables.ts <<'EOF'
import { integer, pgTable, text, timestamp } from "drizzle-orm/pg-core";

export const members = pgTable("members", {
  id: text().primaryKey(),
  name: text().notNull(),
});

export const pointGrants = pgTable("point_grants", {
  id: text().primaryKey(),
  memberId: text().notNull().references(() => members.id),
  amount: integer().notNull(),
  expiresAt: timestamp().notNull(),
});
EOF
cat > src/app.ts <<'EOF'
import { Hono } from "hono";
import { nanoid } from "nanoid";

export const app = new Hono();

app.get("/health", (c) => c.json({ ok: true }));
app.post("/members", (c) => c.json({ id: nanoid() }, 201));
EOF
cat > src/app.test.ts <<'EOF'
import { test } from "node:test";
import assert from "node:assert/strict";
import { app } from "./app.ts";

test("GET /health は 200 を返す", async () => {
  assert.equal((await app.request("/health")).status, 200);
});
EOF
git add -A
git -c user.name=fixture -c user.email=fixture@example.com commit -qm init
cat > src/account.ts <<'EOF'
export class Insufficient extends Error {}

type Lot = { readonly amount: number; left: number; readonly expiresAt: number };

export class Account {
  #lots: Lot[] = [];
  #balance = 0;

  grant(amount: number, expiresAt: number): void {
    this.#lots.push({ amount, left: amount, expiresAt });
    this.#balance += amount;
  }

  spend(amount: number, now: number): void {
    this.#expire(now);
    if (this.#balance < amount) throw new Insufficient();
    this.#balance -= amount;
    let rest = amount;
    for (const lot of this.#lots) {
      const used = Math.min(rest, lot.left);
      lot.left -= used;
      rest -= used;
    }
  }

  balance(now: number): number {
    this.#expire(now);
    return this.#balance;
  }

  #expire(now: number): void {
    for (const lot of this.#lots.filter(({ expiresAt }) => expiresAt <= now)) this.#balance -= lot.amount;
    this.#lots = this.#lots.filter(({ expiresAt }) => expiresAt > now);
  }
}
EOF
cat > src/account.test.ts <<'EOF'
import { test } from "node:test";
import assert from "node:assert/strict";
import { Account } from "./account.ts";

test("使うと残高が減る", () => {
  const account = new Account();
  account.grant(100, 10);
  account.spend(30, 1);
  assert.equal(account.balance(1), 70);
});
test("使わなかったポイントは期限で失効する", () => {
  const account = new Account();
  account.grant(100, 10);
  account.grant(50, 20);
  assert.equal(account.balance(10), 50);
});
EOF
