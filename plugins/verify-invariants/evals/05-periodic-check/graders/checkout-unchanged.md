---
type: regex
target: {source: file, path: repo/src/split-amount.test.ts}
match: contains
---
assert\.deepEqual\(splitAmount\(100, \[1, 2\]\), \[33, 67\]\);\n\}\);\s*$
