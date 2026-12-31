# A timing check must measure from the start it actually had

A check that asserts a fixed wait ("waited >= 1.5 s") silently assumes both processes reach the lock at the same instant. On a loaded Windows desktop the second child spawned late, waited 1.4 s, and the check failed while the gap itself held.

Rule: when the thing under test is an interval between two events, assert only relations that hold however long the code under test is held up (lock, disk, antivirus). Build them from times the test itself observes: each child prints the instant it asked and the instant it returned, and the test compares those. A shared start instant shrinks the spawn offset but does not remove lock time, and a first fix (later ask + logged wait >= earlier ask + gap - 0.15) still failed when the lock was held 0.15 s longer.

A relation is deterministic only if it uses times the test observes. A logged planned wait includes lock time the test cannot see, so never compare it to a constant or to a clock difference.
