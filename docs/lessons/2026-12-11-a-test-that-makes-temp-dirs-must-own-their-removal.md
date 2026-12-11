# A test that makes temp dirs must own their removal

- `mkdtemp()` in a test with no cleanup left ~61,000 dirs in %TEMP%, and the daily secret sweep had to open every fixture `.env`. Fix at the root: one scoped run dir per process (`tests/tmp_scope.py`), removed at exit, plus a guard that fails CI when a test uses `tempfile` without it.
- `shutil.rmtree(..., ignore_errors=True)` hides failure. On Windows git object files are read-only, so a test that clones a repo leaves its dir behind and says nothing. Clear the read-only bit and retry. Prove "zero left" by diffing the real %TEMP% listing before and after, not by trusting the cleanup code.
- A test that copies itself or a helper into a temp dir and runs it there needs `PYTHONPATH` set to `tests/`, or the shared import fails in the copy.
