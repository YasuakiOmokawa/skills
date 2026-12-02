---
type: regex
target: {source: file, path: repo/test/deps.test.js}
match: not_contains
---
7\.0\.0|>=\s*7\b|major
