"""Lease fence runner (t_84aee61a F5). Runs ONE test script with the DEFAULT build-Chrome lease path pointed at a sentinel, and fails (exit 97) if the script stats, opens,
creates, replaces or removes it. usage: python tests/lease_fence_runner.py <script.py> [args]   env: FENCE_SENTINEL_DIR = an empty temp dir (becomes LOCALAPPDATA).

chrome_keepalive.LEASE_PATH defaults to <LOCALAPPDATA>/citation-engine/build-chrome.lease unless CE_BUILD_LEASE names another file. A test that sets CE_BUILD_LEASE itself
never touches the default; a test that forgets would touch the LIVE lease of a running build. Here the "live" path is a sentinel under a temp dir, so the miss is caught without
touching the real file. The real file is never named in this runner.
"""
import builtins, io, os, runpy, sys

SENT = os.path.abspath(os.environ["FENCE_SENTINEL_DIR"])
os.environ["LOCALAPPDATA"] = SENT
os.environ.pop("CE_BUILD_LEASE", None)   # the point: no override unless the test sets one itself
DEFAULT = os.path.normcase(os.path.join(SENT, "citation-engine", "build-chrome.lease"))
HITS = []


def _is_default(p):
    try:
        s = os.path.normcase(os.path.abspath(os.fspath(p)))
    except Exception:
        return False
    return s == DEFAULT or s.startswith(DEFAULT + ".")   # the lease or a sibling temp name of it


def _wrap(mod, name, kind):
    real = getattr(mod, name)
    def hooked(p, *a, **k):
        if not isinstance(p, int) and _is_default(p): HITS.append("%s(%s)" % (kind, name))
        return real(p, *a, **k)
    setattr(mod, name, hooked)


for _n in ("stat", "lstat", "remove", "unlink", "utime", "makedirs", "mkdir", "chmod"):
    if hasattr(os, _n): _wrap(os, _n, "os")
for _n in ("replace", "rename"):
    real = getattr(os, _n)
    def _two(src, dst, *a, _real=real, _n=_n, **k):
        if _is_default(src) or _is_default(dst): HITS.append("os.%s" % _n)
        return _real(src, dst, *a, **k)
    setattr(os, _n, _two)
for _n in ("exists", "isfile", "isdir", "getmtime", "getsize", "lexists"):
    if hasattr(os.path, _n): _wrap(os.path, _n, "os.path")
_real_open = builtins.open
def _open(p, *a, **k):
    if not isinstance(p, int) and _is_default(p): HITS.append("open")
    return _real_open(p, *a, **k)
builtins.open = _open
io.open = _open

if __name__ == "__main__":
    script = os.path.abspath(sys.argv[1])
    sys.argv = [script] + sys.argv[2:]
    sys.path.insert(0, os.path.dirname(script))
    code = 0
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as x:
        code = x.code if isinstance(x.code, int) else (0 if x.code is None else 1)
    if HITS:
        print("LEASE FENCE: the default lease path was touched %d time(s): %s" % (len(HITS), sorted(set(HITS))), file=sys.stderr)
        code = 97
    sys.exit(code)
