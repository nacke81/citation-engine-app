"""Import this before any tempfile use in a test: `import tmp_scope  # noqa: F401`.
One run dir (ce-test-*) holds every temp file of this process and its subprocesses (TMP/TEMP/TMPDIR inherit it).
It is removed at exit, so a test run leaves nothing in the system temp dir. A test that ends with os._exit skips atexit: use sys.exit."""
import atexit, os, shutil, stat, sys, tempfile

if not os.environ.get("CE_TEST_TMP_SCOPE"):
    RUN_DIR = tempfile.mkdtemp(prefix="ce-test-")
    tempfile.tempdir = RUN_DIR
    for _k in ("TMP", "TEMP", "TMPDIR"):
        os.environ[_k] = RUN_DIR
    os.environ["CE_TEST_TMP_SCOPE"] = RUN_DIR
    _owner = os.getpid()

    def _force(func, path, _exc):
        # git object files are read-only on Windows: clear the bit and retry once
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except OSError:
            pass

    def _cleanup():
        if os.getpid() != _owner:
            return
        if sys.version_info >= (3, 12):
            shutil.rmtree(RUN_DIR, onexc=_force)
        else:
            shutil.rmtree(RUN_DIR, onerror=_force)

    atexit.register(_cleanup)
