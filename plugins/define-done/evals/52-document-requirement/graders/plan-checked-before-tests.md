---
type: regex
target: trace
match: contains
flags: s
---
^(?:(?!"name":"(?:Write|Edit)","input":\{[^{}]*?"file_path":"[^"]*repo/test/|"name":"Bash","input":\{"command":"(?!mkdir -p repo)(?:[^"\\]|\\.)*?>>?\s*(?:[^"\\\s]*/)?test/).)*?planned: (?:AC-\d{3}|AC なし)
