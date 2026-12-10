"""Guard (t_e78f4e36): no test may pick a workflow file by directory listing order.
.github/workflows holds more than one file, and os.listdir order is not fixed on the runner, so
`os.listdir(<workflows>)[0]` flakes main CI. Tests must name test-and-deploy.yml. Offline. Run: python tests/ci_workflow_order_guard_test.py"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f" [{d}]" if d else ""), flush=True)

# an index/next() taken straight off a listing: listdir(...)[0], sorted(listdir(...))[0], next(iter(listdir(...)))
PICK = re.compile(r"(listdir|glob|scandir|iterdir)\b[^\n]*\)\s*\)?\s*\[\s*-?\d+\s*\]|next\(\s*iter\(\s*[^\n]*(listdir|glob)")
def offenders(text, name=""):
    """Lines that pick a workflow file by position. Looks at the line and at the `wf = ...workflows` variable it uses."""
    lines = text.splitlines()
    wf_vars = {m.group(1) for l in lines for m in [re.match(r"\s*(\w+)\s*=.*workflows", l)] if m}
    bad = []
    for i, l in enumerate(lines, 1):
        if not PICK.search(l): continue
        if "workflows" in l or any(re.search(r"\b%s\b" % re.escape(v), l) for v in wf_vars):
            bad.append("%s:%d" % (name, i))
    return bad

me = os.path.basename(__file__)
found, scanned = [], 0
for f in sorted(os.listdir(HERE)):
    if not f.endswith(".py") or f == me: continue
    scanned += 1
    found += offenders(open(os.path.join(HERE, f), encoding="utf-8", errors="replace").read(), f)
check("G1 scan really walked tests/ (sanity)", scanned > 20, str(scanned))
check("G2 no test picks a workflow file by listing position", found == [], ", ".join(found))

# the detector itself catches every shape that was in the tree, and ignores the fixed form
bad_shapes = [
    'ci = open(os.path.join(HERE, "..", ".github", "workflows", os.listdir(os.path.join(HERE, "..", ".github", "workflows"))[0])).read()',
    'wf = os.path.join(HERE, "..", ".github", "workflows")\nci = open(os.path.join(wf, os.listdir(wf)[0])).read()',
    'wf = os.path.join(ROOT, ".github", "workflows")\nci = open(os.path.join(wf, sorted(os.listdir(wf))[0])).read()',
]
check("G3 detector flags the three known bad shapes", all(offenders(s) for s in bad_shapes))
check("G4 detector passes the named-file form", not offenders('ci = open(os.path.join(HERE, "..", ".github", "workflows", "test-and-deploy.yml")).read()'))
check("G5 detector ignores unrelated listdir()[0]", not offenders('x = os.listdir(tmp)[0]'))
check("G6 the named workflow file exists", os.path.isfile(os.path.join(HERE, "..", ".github", "workflows", "test-and-deploy.yml")))

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
