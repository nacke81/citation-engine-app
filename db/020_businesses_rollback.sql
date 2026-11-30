-- Rollback of db/020_businesses.sql (kanban t_ee130758). Puts back biz in ('SCC','NM') and the literal two-business view, then drops ce_businesses.
-- REFUSES (raises, nothing changes) while any table holds a business other than SCC or NM: those rows would break the check. Remove or re-home them first.
-- Readback: select pg_get_constraintdef(oid) from pg_constraint where conrelid = 'public.ce_checks'::regclass and contype = 'c' and pg_get_constraintdef(oid) like '%biz%';
begin;

do $$
declare n int;
begin
  select (select count(*) from public.ce_checks where biz not in ('SCC', 'NM'))
       + (select count(*) from public.ce_directory_status where biz not in ('SCC', 'NM'))
       + (select count(*) from public.ce_weekly_metrics where biz not in ('SCC', 'NM')) into n;
  if n > 0 then raise exception 'rollback refused: % rows belong to a business other than SCC or NM', n; end if;
end $$;

create or replace view public.ce_directory_biz with (security_invoker = true) as
select d.domain, b.biz,
       s.last_result, s.last_checked_on, s.last_url, s.last_match, s.last_note,
       s.claim_status, s.claim_evidence_text,
       s.queue_state, s.queue_row_id, s.queue_kind, s.queue_note, s.queue_state_at,
       s.updated_at as status_updated_at,
       s.build_action, s.proof_url, s.proof_nap, s.proof_at, s.proof_nap_match,
       s.reason_code
from public.ce_directories d
cross join (values ('SCC'), ('NM')) as b(biz)
left join public.ce_directory_status s on s.directory = d.domain and s.biz = b.biz;
revoke all on public.ce_directory_biz from anon;
revoke all on public.ce_directory_biz from authenticated;
grant select on public.ce_directory_biz to authenticated;

alter table public.ce_checks drop constraint if exists ce_checks_biz_fkey;
alter table public.ce_directory_status drop constraint if exists ce_directory_status_biz_fkey;
alter table public.ce_weekly_metrics drop constraint if exists ce_weekly_metrics_biz_fkey;
alter table public.ce_checks add constraint ce_checks_biz_check check (biz in ('SCC', 'NM'));
alter table public.ce_directory_status add constraint ce_directory_status_biz_check check (biz in ('SCC', 'NM'));
alter table public.ce_weekly_metrics add constraint ce_weekly_metrics_biz_check check (biz in ('SCC', 'NM'));

drop table if exists public.ce_businesses;

commit;
