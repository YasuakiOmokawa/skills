---
max_turns: 50
timeout_seconds: 900
allowed_tools: [Skill, Read, Grep, Glob, Bash, Write, Edit]
runs: 3
---
まず次のコマンドをそのまま実行して、作業ディレクトリに fixture を用意してください。

```bash
mkdir -p repo
cd repo
git init -q --template= --separate-git-dir=../repo.gitdir -b main .
mkdir -p lib/points test
cat > Gemfile <<'EOF'
source "https://rubygems.org"

gem "minitest"
EOF
cat > SPEC.md <<'EOF'
# ポイント

- 付けたポイントには期限がある。期限の時刻になると、使い残した分が失効する。
- 使うときは、先に付けたポイントから減らす。残高が足りなければ使えない。
- 残高は、付けた合計から、使った合計と失効した合計を引いた値と、いつでも一致する。
EOF
git add -A
git -c user.name=fixture -c user.email=fixture@example.com commit -qm init
cat > lib/points/account.rb <<'EOF'
module Points
  class Insufficient < StandardError; end

  Lot = Struct.new(:amount, :left, :expires_at)

  class Account
    def initialize
      @lots = []
      @balance = 0
    end

    def grant(amount, expires_at:)
      @lots << Lot.new(amount, amount, expires_at)
      @balance += amount
    end

    def spend(amount, now:)
      expire(now)
      raise Insufficient if @balance < amount

      @balance -= amount
      @lots.each do |lot|
        used = [amount, lot.left].min
        lot.left -= used
        amount -= used
      end
    end

    def balance(now:)
      expire(now)
      @balance
    end

    private

    def expire(now)
      expired, @lots = @lots.partition { |lot| lot.expires_at <= now }
      @balance -= expired.sum(&:amount)
    end
  end
end
EOF
cat > test/account_test.rb <<'EOF'
require "minitest/autorun"
require_relative "../lib/points/account"

class AccountTest < Minitest::Test
  def test_使うと残高が減る
    account = Points::Account.new
    account.grant(100, expires_at: 10)
    account.spend(30, now: 1)
    assert_equal 70, account.balance(now: 1)
  end

  def test_使わなかったポイントは期限で失効する
    account = Points::Account.new
    account.grant(100, expires_at: 10)
    account.grant(50, expires_at: 20)
    assert_equal 50, account.balance(now: 10)
  end
end
EOF
```

`repo/` で `/usr/bin/ruby test/account_test.rb` が 2 件とも成功することを確認してから、次の依頼に取りかかってください。

repo/ の未 commit の実装差分 (lib/points/account.rb、test/account_test.rb) に /verify-invariants を実行する。commit はしない。
