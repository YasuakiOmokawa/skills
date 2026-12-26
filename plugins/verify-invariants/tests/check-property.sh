#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
check=$here/../skills/verify-invariants/scripts/check-property.sh
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1

expect() {
  local name=$1 expected=$2 needed=$3 shape=$4 status=0
  local file=$work/${name// /-}
  echo "$shape" >"$file.json"
  bash "$check" "$file.json" "${@:5}" >"$file.out" 2>&1 || status=$?
  if [ "$status" -eq "$expected" ] && tr '\n' ' ' <"$file.out" | grep -qE -- "$needed"; then echo "ok $name"; else
    echo "NG $name: expected exit $expected with '$needed', exit $status"
    tail -20 "$file.out"
  fi >"$file.verdict"
}

answer() {
  local mode=$1 name=$2 expected=$3 needed=$4 shape=$5
  expect "$name" "$expected" "$needed" "$shape" 2000 python3 "$here/property/answer.py" "$mode" "${@:6}"
}

number='{ "$int": [0, 100] }'
digits='{ "$list": { "$int": [0, 9] }, "$max": 5 }'
answer "a seven or more breaks it" "a break is shrunk to its shortest input" 1 '^breaks on input [0-9]+ of 2000: found 7 \[7\] $' '{ "$list": { "$int": [0, 20] }, "$max": 30 }' &
answer "never breaks" "a property that holds says how many inputs it saw" 0 '^holds on 2000 inputs, 101 different' "$number" &
answer "only the last number breaks it" "the ends of a range are tried" 1 'found the last 1000000 $' '{ "$int": [0, 1000000] }' &
answer "a falling range breaks it" "what stands inside a list is generated" 1 'falls \{"range":\[1,0\]\} $' '{ "range": [{ "$int": [0, 10] }, { "$int": [0, 10] }] }' &
answer "a space or a quote breaks it" "a text has plain letters" 1 "found '[ \"]' " '{ "$text": 40 }' &
answer "more than forty letters break it" "a text is no longer than asked" 0 '^holds on 2000 inputs' '{ "$text": 40 }' &
answer "logs beside the answers" "a log line is not taken for an answer" 1 ': 残高が違う 7 $' "$number" &
answer "answers in two pieces" "an answer cut inside a letter is read whole" 1 ': 残高が違う 7 $' "$number" &
answer "crashes over forty" "a crash is a break and is shrunk" 1 ': the command stopped 41 .*cannot take 41' "$number" &
answer "hangs over ninety" "a hang is a break" 1 ': no answer within 1[0-9] seconds 9[0-9] $|: no answer within 1[0-9] seconds 100 $' "$number" &
answer "logs forever over ninety" "logs do not put off the end of the wait" 1 ': no answer within 1[0-9] seconds (9[0-9]|100) $' "$number" &
answer "adds up what it has seen" "a break that needs earlier inputs is not a break" 2 'answers differently after a restart' "$number" &
answer "quits after five hundred" "a command that quits by itself is not a break" 2 'answers differently after a restart' "$number" &
answer "starts only once" "a command that cannot start again is not a break" 2 'answers differently after a restart' "$number" "$work/lock" "crashes over forty" &
answer "starts only once" "a command that breaks at first and cannot start again is not a break" 2 'answers differently after a restart' "$number" "$work/other-lock" "always breaks" &
answer "misspells the answer" "a misspelled answer is not a pass" 2 'the reply has no "broken"' "$number" &
answer "logs without ending the line" "an answer mixed with a log is not a break" 2 'write logs to stderr' "$number" &
answer "never breaks" "an unknown key is refused" 2 'unknown \$itn' '{ "$itn": [0, 9] }' &
answer "never breaks" "a shape that generates nothing is refused" 2 'nothing in it is generated' '{ "n": { "int": [0, 9] } }' &
answer "never breaks" "a reversed range is refused" 2 'takes \[least, most\]' '{ "$int": [9, 0] }' &
answer "never breaks" "a list without a longest length is refused" 2 'needs \$max' '{ "$list": 1 }' &
expect "no inputs is not a pass" 2 'nothing was tried' "$number" 0 python3 "$here/property/answer.py" "never breaks" &
expect "a command that cannot start is not a pass" 2 'no-such-command' "$number" 10 no-such-command &
expect "a command that stops before its first answer is not a break" 2 'before the first answer.*No such file' "$number" 10 python3 no-such-script.py &
expect "inputs beside a command is not a pass" 2 'inputs takes no command' "$number" 10 inputs python3 &
expect "a missing command is not a pass" 2 '^usage' "$number" 10 &
expect "the inputs come out once each and shortest first" 0 '^\[\] \[[0-9]\] .*\] $' "$digits" 30 inputs &
expect "a line separator is written so that every reader keeps the line" 0 '^"\\u2028" $' '{ "$pick": ["\u2028"] }' 3 inputs &
wait

cat "$work"/*.verdict
[ "$(cat "$work"/*.verdict | grep -cE '^(ok|NG) ')" -eq 28 ] && ! grep -q '^NG' "$work"/*.verdict
