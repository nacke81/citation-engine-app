"""Test helper (due_rows_harden_test): a card runner that leaves a grandchild holding the inherited pipes. Not run by CI on its own."""
import sys, subprocess, time
mode = sys.argv[1]
if mode == "grandchild":
    subprocess.Popen([sys.executable, __file__, "solo"])   # inherits our stdout/stderr and outlives us
time.sleep(20)
