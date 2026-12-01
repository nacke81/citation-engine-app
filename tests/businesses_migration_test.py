"""db/020_businesses.sql on a REAL Postgres (kanban t_ee130758, CE v3 slice 1). Run: python tests/businesses_migration_test.py (CI has a postgres service).
Never touches the prod project: it creates its own throwaway database on the server named by CE_PG_PSQL (the psql command, e.g. `psql -h localhost -U postgres`,
with PGPASSWORD in the environment; locally `docker exec -i <container> psql -U postgres`). With CI=true and no CE_PG_PSQL the test FAILS; elsewhere it skips.

  M1 base shape replays (stub, 002, schema, 003..019) and has the old CHECK on all three tables; a made-up business is REFUSED by it (control)
  M2 020 applies on top of rows that already exist: every existing row survives, 0 changed; the three CHECKs become foreign keys to ce_businesses
  M3 a made-up business is still refused until its business row exists; the row comes from the intake file (the same db_row the loader writes); then the status row is accepted.
     0 migration lines name it (020 and the rollback are scanned)
  M4 ce_directory_biz: same columns in the same order, one row per Directory per business (2 -> 3 businesses)
  M5 020 applies twice (idempotent); the page's read grants stay (anon none, authenticated select only)
  M6 rollback refuses while another business has rows, runs when it has none, puts the CHECKs and the two-business view back; 020 applies again after it
"""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"   # t_be2150cd: never write the prod Directory DB; this test only talks to its own throwaway Postgres
import os as _fo; _fo.environ["CE_PORTAL_ENV"] = _fo.path.join(_fo.path.dirname(_fo.path.abspath(__file__)), "no-such-portal.env")  # t_2ddc7067: fail closed, never the prod portal
import re, shlex, subprocess, sys, uuid
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "job"))
import businesses as B

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (("  [%s]" % d) if d else ""), flush=True)

PSQL = os.environ.get("CE_PG_PSQL")
if not PSQL:
    if os.environ.get("CI") == "true":
        print("FAIL CI has no CE_PG_PSQL: the migration test must run in CI"); sys.exit(1)
    print("SKIP no CE_PG_PSQL (set it to a psql command to run this test locally)"); sys.exit(0)

def psql(sql, db):
    p = subprocess.run(shlex.split(PSQL) + ["-d", db, "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql.encode("utf-8"), capture_output=True)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip(), p.stderr.decode("utf-8", "replace").strip()
def one(sql, db):
    rc, out, err = psql(sql, db)
    if rc: raise RuntimeError(err[-400:])
    return out
def refused(sql, db, needle):
    rc, out, err = psql(sql, db); return rc != 0 and needle in err

DB = "ce_mig_" + uuid.uuid4().hex[:10]
rc, out, err = psql("create database %s" % DB, "postgres")
if rc: print("FAIL cannot create the throwaway database: %s" % err[-300:]); sys.exit(1)

def sql_file(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()
ORDER = ["tests/fixtures/pg_stub.sql", "db/002_directories.sql", "db/schema.sql"] + ["db/" + f for f in sorted(os.listdir(os.path.join(ROOT, "db")))
         if re.fullmatch(r"0(0[3-9]|1[0-9])_[a-z0-9_]+\.sql", f) and not f.endswith(".tpl")]
for rel in ORDER:
    rc, out, err = psql(sql_file(rel), DB)
    if rc: print("FAIL base replay stopped at %s: %s" % (rel, err[-300:])); sys.exit(1)
check("M1 the base shape replays (%d files)" % len(ORDER), True)

def checks_on(db):
    return one("select string_agg(conrelid::regclass::text || ':' || pg_get_constraintdef(oid), ' ; ' order by conrelid::regclass::text) from pg_constraint where contype = 'c' and pg_get_constraintdef(oid) like '%biz = ANY%'", db)
c0 = checks_on(DB)
check("M1 the old CHECK is on all three tables (ce_checks, ce_directory_status, ce_weekly_metrics)", all(t in c0 for t in ("ce_checks", "ce_directory_status", "ce_weekly_metrics")), c0)
OWNER = "00000000-0000-0000-0000-0000000000a1"
seed = """
insert into auth.users(id) values ('%(o)s');
insert into ce_runs(id, owner) values ('00000000-0000-0000-0000-0000000000b1', '%(o)s');
insert into ce_checks(owner, run_id, biz, directory, checked_on, result) values ('%(o)s', '00000000-0000-0000-0000-0000000000b1', 'SCC', 'google.com', '2026-11-30', 'found'), ('%(o)s', '00000000-0000-0000-0000-0000000000b1', 'NM', 'google.com', '2026-11-30', 'absent');
insert into ce_directory_status(owner, biz, directory, queue_state, proof_url, proof_nap_match) values
  ('%(o)s', 'SCC', 'n49.com', 'live', 'https://n49.com/a', true), ('%(o)s', 'NM', 'n49.com', 'live', 'https://n49.com/b', true), ('%(o)s', 'NM', 'manta.com', 'submitted', null, null);
insert into ce_weekly_metrics(owner, biz, run_id, week_index, captured_on, metrics) values ('%(o)s', 'SCC', '00000000-0000-0000-0000-0000000000b1', 0, '2026-11-30', '{}'), ('%(o)s', 'NM', '00000000-0000-0000-0000-0000000000b1', 0, '2026-11-30', '{}');
""" % {"o": OWNER}
one(seed, DB)
SNAP = "select md5(string_agg(t::text, '|' order by t::text)) from (select * from %s) t"
def snapshot(db): return [one(SNAP % t, db) for t in ("ce_checks", "ce_directory_status", "ce_weekly_metrics")]
before = snapshot(DB)
cols_before = one("select string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_name = 'ce_directory_biz'", DB)
n_dirs = int(one("select count(*) from ce_directories", DB))
ZSTAT = "insert into ce_directory_status(owner, biz, directory) values ('%s', 'ZZT', 'n49.com')" % OWNER
check("M1 control: the old CHECK refuses a made-up business", refused(ZSTAT, DB, "ce_directory_status_biz_check"))

MIG = sql_file("db/020_businesses.sql")
one(MIG, DB)
after = snapshot(DB)
check("M2 existing rows survive 020 untouched: 2 + 3 + 2 rows, content hash equal on all three tables", before == after and one("select count(*) from ce_directory_status", DB) == "3", "%s vs %s" % (before, after))
fk = one("select string_agg(conrelid::regclass::text, ',' order by 1) from pg_constraint where contype = 'f' and conname like '%_biz_fkey'", DB)
check("M2 the three CHECKs are gone and the three foreign keys to ce_businesses are in", checks_on(DB) == "" and fk == "ce_checks,ce_directory_status,ce_weekly_metrics", "%s | %s" % (checks_on(DB), fk))
check("M2 SCC and NM have their business rows (seeded by 020 so the old rows keep a parent)", one("select string_agg(code || ':' || intake_owner, ',' order by code) from ce_businesses", DB) == "NM:nate,SCC:mike")

check("M3 the made-up business is still refused (no business row): foreign key", refused(ZSTAT, DB, "ce_directory_status_biz_fkey"))
rec = B.load_file(os.path.join(HERE, "fixtures", "businesses", "ok", "zzt.json")); row = B.db_row(rec)
esc = lambda s: s.replace("'", "''")
one("insert into ce_businesses(code, name, category, intake_owner) values ('%s', '%s', '%s', '%s')" % tuple(esc(row[k]) for k in ("code", "name", "category", "intake_owner")), DB)
one(ZSTAT, DB)
check("M3 once its business row exists (the intake file's row) the same status row is accepted: no migration was needed", one("select count(*) from ce_directory_status where biz = 'ZZT'", DB) == "1")
check("M3 control: a code that breaks the code rule is refused by the table itself", refused("insert into ce_businesses(code, name, category, intake_owner) values ('bad code', 'x', 'y', 'nate')", DB, "ce_businesses_code_check"))
text = sql_file("db/020_businesses.sql") + sql_file("db/020_businesses_rollback.sql")
check("M3 0 migration lines name the made-up business", not re.search(r"zzt|pinewick", text, re.I))
check("M3 negative control: the same scan finds a planted line", bool(re.search(r"zzt|pinewick", text + "\ninsert into ce_businesses values ('ZZT');", re.I)))

cols_after = one("select string_agg(column_name, ',' order by ordinal_position) from information_schema.columns where table_name = 'ce_directory_biz'", DB)
check("M4 ce_directory_biz keeps the same columns in the same order", cols_before == cols_after and cols_before.startswith("domain,biz,last_result"), cols_after)
check("M4 one view row per Directory per business: %d x 3 now" % n_dirs, one("select count(*) from ce_directory_biz", DB) == str(3 * n_dirs) and one("select count(distinct biz) from ce_directory_biz", DB) == "3")

one(MIG, DB)
s5 = snapshot(DB)
check("M5 020 applies a second time with no error and no change to the rows (the checks and metrics hashes equal, 3 status rows plus the made-up one, 3 businesses)", s5[0] == before[0] and s5[2] == before[2] and one("select count(*) from ce_directory_status", DB) == "4" and one("select count(*) from ce_businesses", DB) == "3")
grants = one("select string_agg(grantee || ':' || privilege_type, ',' order by grantee, privilege_type) from information_schema.role_table_grants where table_name = 'ce_businesses' and grantee in ('anon', 'authenticated')", DB)
check("M5 grants: authenticated may only SELECT, anon nothing (same posture as ce_directories)", grants == "authenticated:SELECT", grants)

check("M6 rollback REFUSES while the made-up business has rows (nothing changes)", refused(sql_file("db/020_businesses_rollback.sql"), DB, "rollback refused") and one("select count(*) from ce_businesses", DB) == "3")
one("delete from ce_directory_status where biz = 'ZZT'; delete from ce_businesses where code = 'ZZT'", DB)
one(sql_file("db/020_businesses_rollback.sql"), DB)
check("M6 rollback puts the three CHECKs back and drops ce_businesses; the SCC and NM rows are unchanged", all(t in checks_on(DB) for t in ("ce_checks", "ce_directory_status", "ce_weekly_metrics"))
      and one("select to_regclass('public.ce_businesses') is null", DB) == "t" and snapshot(DB) == before)
check("M6 after rollback the view is the two-business view again and the old CHECK refuses the made-up business", one("select count(*) from ce_directory_biz", DB) == str(2 * n_dirs) and refused(ZSTAT, DB, "ce_directory_status_biz_check"))
one(MIG, DB)
check("M6 020 applies again after a rollback and the rows are still the same", snapshot(DB) == before and one("select count(*) from ce_businesses", DB) == "2")

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
