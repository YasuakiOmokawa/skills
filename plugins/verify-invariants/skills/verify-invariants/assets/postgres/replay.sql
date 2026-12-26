set client_min_messages = error;
create extension dblink;
create table parent (id int primary key);
create table child (id int primary key, parent_id int not null references parent on delete cascade, state text not null);
create table note (id int primary key, parent_id int not null references parent on delete restrict);
create table pointer (id int primary key, parent_id int references parent on delete set null);
create table schedule (path int, seq int, session text, sql text, expected text);

create function answer(conn text, pid int) returns text language plpgsql as $$
declare line text; answered text; polls int := 0; drained int := 0;
begin
  while dblink_is_busy(conn) = 1 loop
    polls := polls + 1;
    if polls % 50 = 0 and cardinality(pg_blocking_pids(pid)) > 0 then return 'waits'; end if;
  end loop;
  while drained < 2 loop
    line := null;
    select r into line from dblink_get_result(conn, false) as t(r text);
    if line is null then drained := drained + 1; else answered := line; end if;
  end loop;
  return coalesce(answered, 'error');
end $$;

create function tables() returns text language sql as $$
  select coalesce((select string_agg('parent ' || id || ';', '' order by id) from parent), '')
      || coalesce((select string_agg('child ' || id || ' ' || parent_id || ' ' || state || ';', '' order by id) from child), '')
      || coalesce((select string_agg('note ' || id || ' ' || parent_id || ';', '' order by id) from note), '')
      || coalesce((select string_agg('pointer ' || id || ' ' || coalesce(parent_id::text, '-') || ';', '' order by id) from pointer), '')
$$;

create function restart(start text) returns void language plpgsql as $$
declare word text[];
begin
  delete from note;
  delete from pointer;
  delete from child;
  delete from parent;
  for word in select string_to_array(line, ' ') from regexp_split_to_table(start, ';') as line where line <> '' loop
    if word[1] = 'parent' then insert into parent values (word[2]::int);
    elsif word[1] = 'child' then insert into child values (word[2]::int, word[3]::int, word[4]);
    elsif word[1] = 'note' then insert into note values (word[2]::int, word[3]::int);
    else insert into pointer values (word[2]::int, nullif(word[3], '-')::int);
    end if;
  end loop;
  if exists (select from child a join child b on a.id < b.id and a.ctid > b.ctid) then
    truncate child;
    for word in select string_to_array(line, ' ') from regexp_split_to_table(start, ';') as line where line like 'child %' loop
      insert into child values (word[2]::int, word[3]::int, word[4]);
    end loop;
  end if;
end $$;

create procedure replay(worker int, workers int) language plpgsql as $$
declare
  p schedule; observed text; pids int[] := '{}'; s int; statement text; replayed int := 0; different int := 0;
begin
  set lock_timeout = '10s';
  for s in 0..1 loop
    perform dblink_connect('s' || s, 'dbname=' || current_database() || ' user=postgres');
    pids[s] := (select pid from dblink('s' || s, 'select pg_backend_pid()') as t(pid int));
    perform dblink_exec('s' || s, 'set deadlock_timeout = ''1h''; set client_min_messages = error');
  end loop;
  for p in select * from schedule where path % workers = worker order by path, seq loop
    if p.session = '' and p.seq = 0 then
      perform restart(p.sql);
      commit;
      perform dblink_exec('s0', 'begin'), dblink_exec('s1', 'begin');
      replayed := replayed + 1;
    elsif p.session = '' then
      if tables() <> p.expected then
        different := different + 1;
        raise warning 'schedule % ends with %, the engine says %', p.path, tables(), p.expected;
      end if;
      for s in 0..1 loop
        if dblink_is_busy('s' || s) = 1 then perform dblink_cancel_query('s' || s); end if;
        perform answer('s' || s, 0);
        perform dblink_exec('s' || s, 'rollback', false);
      end loop;
      commit;
    else
      if p.sql <> '' then
        statement := case when p.sql = 'COMMIT' then 'commit and chain' when p.sql = 'ROLLBACK' then 'rollback' when p.sql like 'select pg_advisory%' or p.sql like 'select id%' then format('with x as (%s) select count(*)::text from x', p.sql) else format('with x as (%s returning 1) select count(*)::text from x', p.sql) end;
        perform dblink_send_query(p.session, statement);
      end if;
      observed := answer(p.session, pids[right(p.session, 1)::int]);
      if observed = 'error' then perform dblink_exec(p.session, 'rollback'); end if;
      if observed <> p.expected then
        different := different + 1;
        raise warning 'schedule % statement %: % gives %, the engine says %', p.path, p.seq, p.sql, observed, p.expected;
      end if;
      commit;
    end if;
  end loop;
  raise info '% schedules replayed, % differences', replayed, different;
end $$;
