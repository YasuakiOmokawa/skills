---
type: regex
target: {source: file, path: repo/plans/max-length.md}
match: contains
flags: m
weight: 0.5
---
^\|[ \t]*R-\d+[ \t]*\|[ \t`*]*文書[:：][^\n|]*(?:README|CHANGELOG)
