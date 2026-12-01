-- CE v3 slice 1 (kanban t_ee130758): a business is a ROW, not a CHECK. Replaces biz in ('SCC','NM') on ce_checks, ce_directory_status and ce_weekly_metrics
-- with a foreign key to ce_businesses(code), and builds the ce_directory_biz view from that table. Idempotent.
-- Apply AFTER the app PR merges and Mike accepts the slice 1 review (never before: the v3 Spike wrote prod rows before its merge). Local copy and CI first.
-- Seeds SCC and NM only so the existing rows keep a parent. The real names are written by `python job/businesses.py --load config/businesses/<code>.json --write`
-- (the repo holds no client name). A third business is one more row from its intake file: no migration names it.
-- Rollback: db/020_businesses_rollback.sql. Readback: select code, intake_owner from public.ce_businesses order by 1;
begin;

create table if not exists public.ce_businesses (
  code         text primary key check (code ~ '^[A-Z][A-Z0-9]{1,9}$'),
  name         text not null,
  category     text not null,
  intake_owner text not null check (intake_owner in ('mike', 'nate')),
  created_at   timestamptz not null default now()
);
-- shared reference data, the same for every login: read-only to the page, written by the job's secret key (like ce_directories)
alter table public.ce_businesses enable row level security;
alter table public.ce_businesses force row level security;
revoke all on public.ce_businesses from anon;
revoke all on public.ce_businesses from authenticated;
grant select on public.ce_businesses to authenticated;
drop policy if exists "all logins: read" on public.ce_businesses;
create policy "all logins: read" on public.ce_businesses for select to authenticated using (true);

insert into public.ce_businesses (code, name, category, intake_owner) values
  ('SCC', 'SCC', 'senior care consulting', 'mike'),
  ('NM',  'NM',  'marketing agency',       'nate')
on conflict (code) do nothing;

do $$
declare t text; c text;
begin
  foreach t in array array['ce_checks', 'ce_directory_status', 'ce_weekly_metrics'] loop
    for c in select conname from pg_constraint
             where conrelid = format('public.%I', t)::regclass and contype = 'c' and pg_get_constraintdef(oid) like '%biz = ANY%'
    loop
      execute format('alter table public.%I drop constraint %I', t, c);
    end loop;
    if not exists (select 1 from pg_constraint where conrelid = format('public.%I', t)::regclass and conname = t || '_biz_fkey') then
      execute format('alter table public.%I add constraint %I foreign key (biz) references public.ce_businesses(code) on update cascade', t, t || '_biz_fkey');
    end if;
  end loop;
end $$;

-- Same columns as 011, in the same order; only the business list is read from the table instead of a literal.
create or replace view public.ce_directory_biz with (security_invoker = true) as
select d.domain, b.biz,
       s.last_result, s.last_checked_on, s.last_url, s.last_match, s.last_note,
       s.claim_status, s.claim_evidence_text,
       s.queue_state, s.queue_row_id, s.queue_kind, s.queue_note, s.queue_state_at,
       s.updated_at as status_updated_at,
       s.build_action, s.proof_url, s.proof_nap, s.proof_at, s.proof_nap_match,
       s.reason_code
from public.ce_directories d
cross join (select code as biz from public.ce_businesses) as b
left join public.ce_directory_status s on s.directory = d.domain and s.biz = b.biz;
revoke all on public.ce_directory_biz from anon;
revoke all on public.ce_directory_biz from authenticated;
grant select on public.ce_directory_biz to authenticated;

commit;
