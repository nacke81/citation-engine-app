"""Guard: no test may leak temp dirs into the system temp dir.
(a) static: every tests/*.py that mentions tempfile/mkdtemp/NamedTemporaryFile/TemporaryDirectory also imports tmp_scope.
(b) live: tests/bw_seat_env_test.py run with TMP/TEMP/TMPDIR at a fresh empty dir exits 0 and leaves that dir empty.
Deliberately does NOT import tmp_scope. Run: python tests/tmp_scope_guard_test.py (CI). Exit 1 on any failure."""
import os, re, subprocess, sys, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
EXEMPT = {"tmp_scope.py", "tmp_scope_guard_test.py"}
MENTION = re.compile(r"tempfile|mkdtemp|NamedTemporaryFile|TemporaryDirectory")
IMPORTS = re.compile(r"^import tmp_scope\b", re.M)
OS_EXIT = re.compile(r"\bos\._exit\s*\(")
fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(detail)))
    if not cond:
        fails.append(name)


missing, os_exit = [], []
for fn in sorted(os.listdir(HERE)):
    if not fn.endswith(".py") or fn in EXEMPT:
        continue
    with open(os.path.join(HERE, fn), encoding="utf-8") as f:
        text = f.read()
    if MENTION.search(text) and not IMPORTS.search(text):
        missing.append(fn)
    if OS_EXIT.search(text) and MENTION.search(text):
        os_exit.append(fn)
check("every tests/*.py using tempfile imports tmp_scope", not missing, missing)
check("no tempfile-using test ends with os._exit (skips atexit cleanup)", not os_exit, os_exit)

scratch = tempfile.mkdtemp(prefix="ce-guard-")
try:
    env = dict(os.environ)
    env.pop("CE_TEST_TMP_SCOPE", None)
    for k in ("TMP", "TEMP", "TMPDIR"):
        env[k] = scratch
    r = subprocess.run([sys.executable, os.path.join(HERE, "bw_seat_env_test.py")], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
    check("bw_seat_env_test.py exits 0 under a scoped temp dir", r.returncode == 0, r.stdout[-800:])
    left = sorted(os.listdir(scratch))
    check("scoped temp dir is empty afterwards", not left, left)
finally:
    shutil.rmtree(scratch, ignore_errors=True)

sys.exit(1 if fails else 0)
