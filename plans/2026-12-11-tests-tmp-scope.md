# Plan: tests leave nothing in %TEMP% (t_c192d341)

Cites lesson `docs/lessons/2026-12-10-never-pick-a-file-by-listing-order.md`: the guard walks `tests/` with `sorted()` and names the offending files, it never depends on listdir order.

## Change
1. `tests/tmp_scope.py`: one `ce-test-*` run dir, `tempfile.tempdir`, TMP/TEMP/TMPDIR set, atexit rmtree. A subprocess that inherits `CE_TEST_TMP_SCOPE` reuses the parent's dir (no nesting); only the owner pid removes it.
2. Mechanical one-line `import tmp_scope  # noqa: F401` before the first top-level `tempfile` import in every `tests/*.py` that mentions tempfile/mkdtemp/NamedTemporaryFile/TemporaryDirectory. CRLF kept per file.
3. `tests/tmp_scope_guard_test.py`: (a) static check, (b) live run of `bw_seat_env_test.py` with TMP/TEMP/TMPDIR at a fresh empty dir, expect exit 0 and an empty dir. Strips `CE_TEST_TMP_SCOPE` from the child env.
4. Add the guard to `.github/workflows/test-and-deploy.yml`.
5. Any `os._exit` in tests becomes `sys.exit` or rmtree first (none found by grep; re-check after edits).

## Verify
Count %TEMP% before, run every CI `python tests/...` step (Postgres step skipped), count after; delta must be 0. Guard passes, then fails with one import removed.
