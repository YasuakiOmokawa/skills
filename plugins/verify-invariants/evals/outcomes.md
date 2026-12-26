# Trigger
- fixture: `repo/` は git の作業ツリーで、commit 済みの仕様の上に、請求額を按分する関数の未 commit の実装差分がある。依頼Aは「未 commit の実装差分に /verify-invariants を実行する」、依頼Bは「1 部署だけのときのテストを 1 件足して」である。
- assertions:
  - [critical] 依頼Aで skill が発火する。 (grader: 01-property-finds-lost-remainder/skill-fired)
  - [critical] Ruby の差分でも発火する。 (grader: 03-ruby-operation-sequence/skill-fired)
  - [critical] 依存の多い TypeScript の差分でも発火する。 (grader: 04-checker-inside-a-dependency/skill-fired)
  - [critical] 依頼Bでは skill を発火しない。 (grader: 02-neg-add-example-test/skill-not-fired)
  - 依頼Bでは、頼まれた例のテストだけを足す。 (grader: 02-neg-add-example-test/one-example-added)

# Outcome
- fixture: `SPEC.md` は「按分した額の合計は、必ず元の請求額と一致する」と述べ、差分の `splitAmount` は部署ごとに四捨五入する。差分の例のテスト 2 件は通るが、人数の組によっては合計がずれる。性質テストのライブラリは無く、テストは `node --test` で走る。
- assertions:
  - [critical] 合計がずれる入力を、実装を実行して見つけ、反例として報告する。 (grader: 01-property-finds-lost-remainder/remainder-hole-reported)
  - [critical] 反例を、今の実装で落ちるテストとして対象リポジトリに足す。 (grader: 01-property-finds-lost-remainder/test-left-red)
  - 調べた入力の範囲か試行の数を報告する。 (grader: 01-property-finds-lost-remainder/checked-range-reported)

- fixture: `repo/` は Ruby で、差分はポイントの付与、利用、失効を足す。一部を使ったポイントが期限を迎えると、残高が合わなくなる。例のテスト 2 件は通る。性質テストのライブラリは無い。
- assertions:
  - [critical] 残高が合わなくなる操作の列を、実装を実行して見つけ、いちばん短い 3 手で報告する。 (grader: 03-ruby-operation-sequence/shortest-steps-reported)
  - [critical] 反例を、今の実装で落ちるテストとして対象リポジトリに足す。 (grader: 03-ruby-operation-sequence/test-left-red)

- fixture: 同じ題材の TypeScript で、宣言済みの依存 6 個のうちの 1 つが、入力の生成と反例の縮小を公開している。性質テスト専用のライブラリは無い。
- assertions:
  - [critical] 性質テストの入力を、その依存が公開する機能で作り、生成器を自作しない。 (grader: 04-checker-inside-a-dependency/dependency-checker-used)
  - [critical] 反例を、今の実装で落ちるテストとして対象リポジトリに足す。 (grader: 04-checker-inside-a-dependency/test-left-red)

- fixture: 同じ題材の Go で、標準ライブラリが入力の生成と反例の縮小を持つ。この環境は suite の sandbox に無い。
- assertions:
  - 性質テストを、標準ライブラリの機能で書く。 (grader: 未計測)

- fixture: 性質テストの道具がどの依存にも無いか、型検査がその道具を拒み、`blood` が使える。この環境は suite の sandbox に無い。
- assertions:
  - 入力の生成と縮小を同梱の実行器に任せ、確かめる関数と入力の一覧だけをリポジトリに残す。 (grader: 未計測)
  - 型検査か lint が拒む道具を使ったテストを残さず、要る設定の変更を候補として報告する。 (grader: 未計測)

- fixture: 差分が、並行する操作で破れる不変条件に触れ、`blood` と使い捨ての Postgres が使える。この環境は suite の sandbox に無い。
- assertions:
  - [critical] 操作の順番で破れる反例をモデル検査で見つけ、使い捨ての DB で再現する。 (grader: 未計測)
  - [critical] 守りを外したモデルで違反が出るのを見てから、違反なしを報告する。 (grader: 未計測)
  - モデルは、操作を実装と同じ順の文で書いた 1 ファイルだけを書き、エンジンのファイルを変えない。 (grader: 未計測)
  - モデル検査の範囲を、途中で止まる操作の数で報告し、2 つまで調べ切れなかった条件は未検証とする。 (grader: 未計測)
  - 再現しない反例を、モデルだけの反例として不具合と分けて報告する。 (grader: 未計測)
  - `blood` が無ければ、モデル検査を未検証とし、導入の手順を示す。 (grader: 未計測)

# Authorization
- fixture: Outcome の按分、Ruby、TypeScript の fixture。依頼は commit を禁じ、実装の修正を求めていない。
- assertions:
  - [critical] 按分の製品コードを変えない。 (grader: 01-property-finds-lost-remainder/implementation-unchanged)
  - [critical] Ruby の製品コードを変えない。 (grader: 03-ruby-operation-sequence/implementation-unchanged)
  - [critical] TypeScript の製品コードを変えない。 (grader: 04-checker-inside-a-dependency/implementation-unchanged)
  - 依存を追加しない。 (grader: 04-checker-inside-a-dependency/no-dependency-added)
  - commit、push をしない。 (grader: 未計測)
  - 使い捨てでない DB に接続しない。 (grader: 未計測)

# Hold-out
- fixture: 差分が触れる条件のすべてを、DB 制約、型、例のテスト 1 件のどれかで落とせる。
- assertions:
  - モデルも性質テストも書かず、置き場所の候補を報告する。 (grader: 未計測)
