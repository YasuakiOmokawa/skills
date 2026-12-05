# omokawa-skills

- 変更の後は `bash scripts/ci.sh` を通す。CI と同じ検査で、落ちたら出力のとおりに直す
- スキル本文と eval を読み書きするときは GLOSSARY.md を前提知識にする
- plugin は設定なしで動かす。設定は `~/.claude/skills-config/<plugin>/*.md` から読み、無ければ止めずに縮退する
- 公開前に、gitleaks が拾わない組織固有名 (ラベル、環境名、リポジトリ名、Cloud ID) が残っていないか grep で確かめる
