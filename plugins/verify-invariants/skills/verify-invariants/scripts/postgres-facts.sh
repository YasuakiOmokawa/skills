#!/usr/bin/env bash
set -euo pipefail

image=${1:-postgres:16.8-alpine3.21}
container=verify-invariants-pg-$$
results=$(mktemp -d)

cleanup() {
  docker rm -f "$container" >/dev/null 2>&1 || true
  rm -rf "$results"
}
trap cleanup EXIT

query() { docker exec -i "$container" psql -U postgres -d "$1" -v ON_ERROR_STOP=1 -qAt 2>&1; }

seed() {
  query postgres <<<"create database $1"
  query "$1" <<'SQL'
create table parent (id int primary key, label text);
create table child (id int primary key, parent_id int references parent, state text);
insert into parent values (1, 'p');
insert into child values (1, 1, 'on'), (2, 1, 'off');
SQL
}

hold() { query "$1" <<<"begin; $2; select pg_sleep(${3:-1.5}); commit;" >/dev/null; }

verdict() { if [ "$2" = "$3" ]; then echo "OK $1"; else echo "NG $1: expected '$2', observed '$3'"; fi; }

row_is_locked() {
  if query "$1" <<<"select 1 from child where id = $2 for update nowait" >/dev/null; then echo free; else echo locked; fi
}

waiter_after() {
  local db=$1 change=$2
  hold "$db" "$change" &
  sleep 0.5
  query "$db" <<<"begin; select id from child where state = 'on' order by id for update; select pg_sleep(2); commit;" | grep . | tr '\n' ' ' >"$results/$db.returned" &
  sleep 1.8
}

f1() {
  seed f1
  waiter_after f1 "update child set state = 'on' where id = 2; update child set state = 'on' where id = 1"
  verdict F1 free "$(row_is_locked f1 2)"
  wait
}

f2() {
  seed f2
  waiter_after f2 "update child set state = 'off' where id = 1"
  verdict F2 locked "$(row_is_locked f2 1)"
  wait
  verdict F2-returned "" "$(tr -d ' ' <"$results/f2.returned")"
}

f3() {
  seed f3
  hold f3 "delete from child where id = 1" &
  sleep 0.5
  local waiter
  for waiter in 1 2; do
    query f3 <<<"begin; select id from child where state = 'on' for update; select 'past the lock' from pg_sleep(2); commit;" | grep . >"$results/f3.waiter$waiter" &
  done
  sleep 1.8
  verdict F3 2 "$(query f3 <<<"select count(*) from pg_stat_activity where datname = 'f3' and wait_event = 'PgSleep'")"
  wait
  verdict F3-returned "past the lock" "$(cat "$results/f3.waiter1")"
}

f4() {
  seed f4
  hold f4 "select id from child for update" &
  sleep 0.5
  verdict F4 "" "$(query f4 <<<"set lock_timeout = '300ms'; insert into child values (3, 1, 'on')")"
  wait
}

f5() {
  seed f5
  hold f5 "update child set state = 'on' where id = 2" &
  sleep 0.5
  verdict F5 1 "$(query f5 <<<"set lock_timeout = '300ms'; with changed as (update child set state = 'done' where state = 'on' returning id) select count(*) from changed")"
  wait
}

f6() {
  seed f6
  hold f6 "select id from parent for no key update" &
  sleep 0.5
  verdict F6-no-key-update "" "$(query f6 <<<"set lock_timeout = '300ms'; insert into child values (3, 1, 'on')")"
  wait
  hold f6 "select id from parent for update" &
  sleep 0.5
  verdict F6-update "ERROR:  canceling statement due to lock timeout" "$(query f6 <<<"set lock_timeout = '300ms'; insert into child values (4, 1, 'on')" | grep '^ERROR' || true)"
  wait
}

insert_below_two() {
  echo "insert into child select $1, 1, 'on' where (select count(*) from child where state = 'on') < 2"
}

f7() {
  seed f7
  hold f7 "$(insert_below_two 3)" &
  sleep 0.5
  query f7 <<<"$(insert_below_two 4)"
  wait
  verdict F7 3 "$(query f7 <<<"select count(*) from child where state = 'on'")"
}

f8() {
  seed f8
  hold f8 "select id from parent for no key update; $(insert_below_two 3)" &
  sleep 0.5
  query f8 <<<"with locked as materialized (select id from parent for no key update) insert into child select 4, id, 'on' from locked where (select count(*) from child where state = 'on') < 2"
  wait
  verdict F8 3 "$(query f8 <<<"select count(*) from child where state = 'on'")"
  query f8 <<<"delete from child where id in (3, 4)"
  hold f8 "select id from parent for no key update; $(insert_below_two 3)" &
  sleep 0.5
  query f8 <<<"begin; select from parent for no key update; $(insert_below_two 4); commit;" >/dev/null
  wait
  verdict F8-lock-first 2 "$(query f8 <<<"select count(*) from child where state = 'on'")"
}

f9() {
  seed f9
  hold f9 "insert into child values (3, 1, 'on')" &
  sleep 0.5
  verdict F9 "" "$(query f9 <<<"insert into child values (3, 1, 'on') on conflict do nothing returning id")"
  wait
}

f10() {
  seed f10
  query f10 <<<"insert into parent values (2, 'q')"
  hold f10 "delete from parent where id = 2" &
  sleep 0.5
  verdict F10 "insert or update on table" "$(query f10 <<<"insert into child values (3, 2, 'on')" | grep -o 'insert or update on table' || true)"
  wait
}

f11() {
  seed f11
  query f11 <<<"create table member (id int primary key, parent_id int references parent on delete cascade); insert into parent values (2, 'q')"
  hold f11 "insert into member values (1, 2)" &
  sleep 0.5
  verdict F11 1 "$(query f11 <<<"with gone as (delete from parent where id = 2 returning id) select count(*) from gone")"
  wait
  verdict F11-cascaded 0 "$(query f11 <<<"select count(*) from member")"
}

docker run -d --rm --name "$container" -e POSTGRES_PASSWORD=disposable "$image" >/dev/null
until docker exec "$container" psql -U postgres -h 127.0.0.1 -c 'select 1' >/dev/null 2>&1; do sleep 0.3; done

facts=(f1 f2 f3 f4 f5 f6 f7 f8 f9 f10 f11)
for fact in "${facts[@]}"; do "$fact" >"$results/$fact" 2>&1 & done
wait
for fact in "${facts[@]}"; do cat "$results/$fact"; done
! grep -q '^NG' "${facts[@]/#/$results/}"
