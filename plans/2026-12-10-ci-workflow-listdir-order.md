# Plan: tests must not pick a workflow file by listdir order (t_e78f4e36)

Cites lesson `docs/lessons/2026-12-10-a-type-name-is-not-a-reason-and-silence-is-not-a-health-check.md` (latest at start): a check that passes by luck proves nothing. Here a "CI runs this file" check read whichever workflow listed first, so it passed on the PR run and failed on main for the same tree.

## Items
1. Six hits of `os.listdir(<workflows>)[0]`: batch16, batch17, batch18, batch19, batch20, build_chrome_leak. Each now reads `test-and-deploy.yml` by name. Nothing else in those files changes.
2. New `tests/ci_workflow_order_guard_test.py`: scans tests/*.py (not itself) and fails on any listing-position pick of a workflow file, direct or via a `wf = ...workflows` variable. Self-checks its detector against the three old shapes. Wired into test-and-deploy.yml.
3. Lesson: `docs/lessons/2026-12-10-never-pick-a-file-by-listing-order.md`.

## Proof
Run all six touched tests plus the guard. Prove the guard fails on the pre-fix tree (stash the fix).
