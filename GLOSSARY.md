# Repository context

## Contracts

- Skillは別skillを暗黙起動せず、必要な後続作業を結果として返す。
- PoC、プロトタイプ、Design Docの受け渡しは、出力先直下の案件ディレクトリ（`<案件slug>/`）にある `poc.md` のパスで行う。`poc.md` の見出し（問い、星取表、結論、PR、申し送り、Prototype）と `design-doc.md` は後続skillが読むmachine contract。
- 固定見出し、ID、列、状態値は、skill外のconsumerが実際に読む場合だけmachine contractとする。
- `check-pr` の検査結果ブロック (マーカー、`検査した commit` の行、表の列、判定の値) は、CIが読むmachine contract。
- 外部状態の変更と破壊的操作は、正確な対象と変更内容が依頼で承認された場合だけ行う。例外として、`build-poc` と `build-prototype` の起動は、検証用ブランチのpushと、元のブランチをbaseとするdraft PRの作成の承認を含む。PRのURLは後続skillが読む。依頼が外部状態の変更を禁じる場合は行わない。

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

### PR の検査 (check-pr)

**検査項目表**:
リポジトリが持つ、PR で確かめる項目の表。行は ID、対象の glob、成り立つか成り立たないかを言える 1 文の項目から成る。対象の glob が変更ファイルに一致した行だけが、その PR の検査項目になる。決まった形で照合できる項目は、この表ではなく lint やテストに置く。
_Avoid_: チェックリスト (PR テンプレートの、人がチェックを付ける欄と紛れる)

**検査結果ブロック**:
check-pr が作る、検査した commit の SHA と、行ごとの判定・根拠の表。開始と終了のマーカーで囲み、PR 本文に置く。SHA が PR の最新の commit と違えば、そのブロックは古い。
_Avoid_: レビュー結果 (レビュー指摘の台帳と紛れる)
