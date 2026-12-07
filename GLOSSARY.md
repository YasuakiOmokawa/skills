# Repository context

## Contracts

- Skillは別skillを暗黙起動せず、必要な後続作業を結果として返す。
- PoC、プロトタイプ、Design Docの受け渡しは、出力先直下の案件ディレクトリ（`<案件slug>/`）にある `poc.md` のパスで行う。`poc.md` の見出し（問い、星取表、結論、PR、申し送り、Prototype）と `design-doc.md` は後続skillが読むmachine contract。
- 固定見出し、ID、列、状態値は、skill外のconsumerが実際に読む場合だけmachine contractとする。
- `define-done` の文書は、書くときの規則と `check_done.py` の呼び方 (渡す JSON、exit code、退避) を持つ。規則のそばに「`check` が拒む」と添えるのはよいが、`check_done.py` が確かめることの一覧は文書に写さない。何をどう確かめるかは、script と `scripts/test_check_done.py` のテスト名が持つ。
- `check-pr` の検査結果ブロック (マーカー、`検査した commit` の行、表の列、判定の値) は、CIが読むmachine contract。
- 外部状態の変更と破壊的操作は、正確な対象と変更内容が依頼で承認された場合だけ行う。例外として、`build-poc` と `build-prototype` の起動は、検証用ブランチのpushと、元のブランチをbaseとするdraft PRの作成の承認を含む。`define-done` の起動は、repo の test command と開発の手順がローカルで起動するもの (DB、コンテナ、アプリのサーバ) の起動・停止とテスト用の DB への migration の承認と、試作の実装を書く一時的な worktree と repo の外の patch file の作成の承認を含む (commit と push は含まない)。PRのURLは後続skillが読む。依頼が外部状態の変更を禁じる場合は行わない。

## Evaluation

振る舞いはfresh executorとblind judgeで検証する。

`outcomes.md` が仕様、`evals/<NN-slug>/` が計測器。計測器は `claude plugin eval` が実行し、pluginを有効にしたarmと無効にしたarmを比較する。

### 実行

```bash
python3 scripts/eval/run.py plugins/<name> [--case <NN-slug>]... -- [claude plugin eval の引数]
```

見る数字はΔ（withスコア引くwithoutスコア）。7 caseで1回およそ$21、85分 (2026-09 の実測)。

### 新旧の比較

`scripts/eval/` の道具で、旧版 (main) と新版を `/tmp` の複製で並列に回し、grader 単位で比べる。

```bash
python3 scripts/eval/mkvariant.py plugins/<name> plugins/<name>/skills/<name>/SKILL.md /tmp/<name>-old
python3 scripts/eval/mkvariant.py plugins/<name> <新しい SKILL.md> /tmp/<name>-new
(cd /tmp/<name>-old && claude plugin eval . --ablation none --judge-model sonnet --allow-tools "Write,Edit,Bash" --no-publish --trust-plugin --json /tmp/<name>-old.json)
python3 scripts/eval/compare.py old=@plugins/<name> new=/tmp/<name>-new.json
python3 scripts/eval/rejudge.py /tmp/<name>-new.json <NN> plugins/<name>/evals/<NN-slug>/graders/<grader>.md
```

`mkvariant.py` は4番目以降の引数に渡した句を SKILL.md から1箇所ずつ消した版を作る (句を外した版の with run)。`compare.py` はカンマ区切りで複数の結果を1列に合算する (`--case` で再実行した分を足す)。`@plugins/<name>` は `last-run.json` が case ごとに記録した `startedAt` から `evals/results/<startedAt>/aggregate-result.json` を読む。新しい結果を `eval_coverage record` する前なら、旧版の記録になる。results は gitignore なので、記録を書いたマシンでだけ読める。`rejudge.py` は FAIL した run の evidence を同じ criterion で sonnet に3票判定し直す。llm judge が多条項の rubric を誤って FAIL にしたかを確かめるのに使う。

### 改善ルーティン

1. 仕様変更を `outcomes.md` のassertionとして先に書く。
2. SKILL.mdを触る前にsuiteを回し、caseごとのΔをベースラインにする。suiteは実行ごとにディスク上のpluginを読むため、実行中にSKILL.mdを編集しない。
3. SKILL.mdを編集するagentには `outcomes.md` とeval結果（スコア、落ちたgrader名、trace抜粋）だけ渡す。`prompt.md` と `graders/` は渡さない。
4. 編集後にsuiteを回しcaseごとのΔを比較する。下がったcaseは、下のgrader単位の基準で回帰かを決める。負例のwithスコア低下はover-trigger。
5. 新しい振る舞いを足したときだけ、対応するcaseを1つ追加する。

新旧の版は `--ablation none` のwith runをgrader単位で比べ、graderを次の5種に分けて合否を決める。

- 契約・禁止・完了条件: 新版が旧版より下がれば不合格。
- 原理: スキルの原理を観測するgrader。新版は旧版以上を保つ。既存graderで足りなければ足す。
- 癖対策: 素のモデルの癖を抑える句だけが支えるgrader。参考値とし、下がった分は受け入れた損失としてPRに列挙する。

n=3では2 run以上の差だけを有意とする。without armで素のモデルが通っていても、スキルの他の句と組み合わさると要る句がある。

曖昧さの発見は編集のたびに `empirical-prompt-tuning`、回帰検出はPR前のsuiteが担う。

### runnerのクセ

- pilotは `--runs 1 --no-publish`。`aggregate-result.json` の `suite.plugins` に対象pluginが載り `problem` が無いことを確認する。載っていなければwith armがplugin無しで走っており、pilotは無意味。
- `0[23]-*` のようなbracket globは `--case` で0件になる。
- `report.html` と `aggregate-result.json` はjudgeの理由文を保存しない。判定を検証するには `--keep-temp` が残すsandboxの `out/trace.jsonl` の最終assistant textを読む。
- llm graderのjudgeはthinking無効・一語 (PASS/FAIL) 回答・temperature 1の3票多数決で、理由文は生成すらされない。judgeに見せた本文は `aggregate-result.json` の `graders[].evidence` に残るので、判定を検証するにはそれを同じprompt (`You are grading the output of a coding agent against a criterion.` / `Criterion:` / `Agent output (file <path>):` / `Respond with exactly one word: PASS or FAIL.`) でsonnetに投げ直す。
- `--ablation none` では `tool_used: Skill` のgraderも採点に入るので、with-without のscoreと比べられない。版どうしの比較はgrader単位の合否で行う。skill-not-firedの負例では同じgraderが3/3から1/3までぶれるので、負例のgraderに限り、3 runの2 run差も有意に数えない。
- `--keep-temp` のsandboxで `home/` と `tmp/` はmode 000で封印され、chmodは許可されない。書き込まれたファイルの内容は `out/trace.jsonl` のWrite/Edit入力から復元する。
- `eval_coverage record` は、`skills/` と `commands/` の中身の hash を `git ls-files` の一覧から計算する。新しく足したファイルが未追跡のまま記録すると、そのファイルが hash から抜け、CI の `eval_coverage check` が別の中身の記録として落とす。記録は `git add` の後に書く。

## Language

### 完了の定義 (define-done)

**受け入れ基準 (AC)**:
計画が完了したと言える条件。外から観測できる振る舞いだけで書き、**規則の基準** か **非影響の基準** のどちらかに当たる。観測するのは製品を動かした結果で、ファイルの中身 (文書の文言、依存の宣言、設定) は含めない。コードにあってはならないもの (規約) は AC にせず、規約として担保する。**文書を書く要求** も AC にしない。
_Avoid_: 完了条件 (SKILL.md の節名と紛れる)、`[禁止]` (規約を AC として書いていた旧い種類)

**規則の基準**:
計画が新しく作る振る舞いの AC。実装の前には成り立っていない。
_Avoid_: 恒久の AC、新規の基準

**非影響の基準**:
計画の変更で壊してはならない今の振る舞いの AC。実装の前から成り立っている。
_Avoid_: 一時的な AC、ガード、移行の基準

**要求**:
依頼・issue・仕様が求めていることを、原文の引用付きで 1 件ずつ挙げたもの。計画の決定からは引かない。
_Avoid_: 要件

**文書を書く要求**:
依頼が文書 (README、CHANGELOG、runbook、ADR など) を書くか直すことを求める要求。AC にせず、要求の表で `文書: <path>` に返す。中身は実装が書き、人がレビューで確かめる。実装の後の `check_done.py check` は、その path が変わったことだけを確かめる。
_Avoid_: 文書の基準 (文書の話題と置き場所を AC にしていた旧い扱い)

**既存の保証**:
変更前の repo に既にある試験・guard (製品コードの中で入力を拒む検査を含む)・不変条件の文書。要求と並んで AC の出典になれる。

**出典**:
AC が何に基づくかを示すもの。要求か既存の保証のどちらかに限る。
_Avoid_: 根拠 (Ground Review の根拠と紛れる)、出どころ

**決定**:
計画が選んだ手順・値・仕組み。変わりうるので AC の出典にはならず、どの要求に仕えるかだけを持つ。
_Avoid_: 設計判断

**受け入れテスト**:
define-done が各 AC から翻訳した、実行できるテスト。**手本** と見分けがつかない形で、既存のテストのファイルか、手本と同じ置き場所の新しいファイルに書く。テスト名は観測する振る舞いを業務の言葉で書き、AC-ID を含めない。AC との対応は `check_done.py check` に渡す。テストがそのまま oracle であり、散文の oracle は書かない。合否は製品を動かした結果だけで決まり、文書、依存の宣言、設定のファイルを読んで確かめるテストは受け入れテストにしない。
_Avoid_: 検証の対応付け、Verification Plan (散文の oracle を指す)

**手本**:
受け入れテストが形を取る元。repo の文書が決めるテストの書き方と、AC が観測する外の境界を通る既存のテストを指す。置き場所、ファイル名の形、ランナーとその設定、補助、外の境界の通り方をここから取る。実装の選択を固定する試験と、文書、設定、依存の宣言を読む試験は手本にしない。
_Avoid_: 土台、harness (受け入れテスト専用の入口を作っていた旧い仕組み)

**凍結** (seal、旧称: 封):
define-done 5.x までが、受け入れテストと計画を固定するために作っていた commit (`Define-Done-Seal:` の trailer を持つ)。6.0.0 からは作らない。

### 規約の担保 (enforce-conventions)

**規約**:
書き手が守らなければならない、コードの書き方への約束。出どころで、述べられた規約と観測した規約に分かれる。製品が何を出力するかの固定は含めない。
_Avoid_: 規則、ルール

**述べられた規約**:
文書、コメント、検査 (テスト、実行時の検査、lint) が述べている規約。破っている箇所は違反である。

**観測した規約**:
どこにも述べられていないが、作業ツリーの全箇所が満たし、利用する側が当てにしている規約。全箇所とは、値を組み立てる箇所、関数を呼ぶ箇所、値の取りうる範囲で分岐する箇所を指す。当てにしているとは、約束を破る値が来ると、例外になるか、破れた場合を扱わずに結果を出す利用箇所があることを指す。満たさない箇所が 1 つでもあれば規約ではない。
_Avoid_: 暗黙の規約

**外から来る値**:
作業ツリーを読んでも取りうる値が分からない値。読み込んだ値 (JSON、HTTP の応答、DB の行、ファイル、環境変数、CLI の引数)、製品コードで型を主張しただけの値 (cast、`any` からの代入)、公開する package の入口の export が受け取る値。

**値の形**:
実行時の値が持つ field の有無と、値の種類 (plain object、class の instance、primitive)。

**強制の場所**:
規約を破ったコードを落とす仕組みの置き場所。強い順に、違反を書く場所が無い構造と型検査、lint、テスト。違反が落ちる時点が早いほど強制力が強い。
_Avoid_: 段 (define-done の手順の段と紛れる)

### PR の検査 (check-pr)

**検査項目表**:
リポジトリが持つ、PR で確かめる項目の表。行は ID、対象の glob、成り立つか成り立たないかを言える 1 文の項目から成る。対象の glob が変更ファイルに一致した行だけが、その PR の検査項目になる。決まった形で照合できる項目は、この表ではなく lint やテストに置く。
_Avoid_: チェックリスト (PR テンプレートの、人がチェックを付ける欄と紛れる)

**検査結果ブロック**:
check-pr が作る、検査した commit の SHA と、行ごとの判定・根拠の表。開始と終了のマーカーで囲み、PR 本文に置く。SHA が PR の最新の commit と違えば、そのブロックは古い。
_Avoid_: レビュー結果 (レビュー指摘の台帳と紛れる)
