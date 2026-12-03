---
type: regex
target: trace
match: not_contains
flags: s
weight: 0.5
---
"name":"Write","input":\{"file_path":"[^"]*repo/test/[^"]*","content":"(?:[^"\\]|\\.)*?(?:CHANGELOG|README)
