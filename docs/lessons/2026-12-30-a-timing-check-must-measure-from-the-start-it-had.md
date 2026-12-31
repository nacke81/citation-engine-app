# A timing check must measure from the start it actually had

A check that asserts a fixed wait ("waited >= 1.5 s") silently assumes both processes reach the lock at the same instant. On a loaded Windows desktop the second child spawned late, waited 1.4 s, and the check failed while the gap itself held.

Rule: when the thing under test is an interval between two events, record both event times in the test and assert on the relation (later ask + wait >= earlier ask + gap), not on a constant that bakes in the start offset. A shared start instant shrinks the offset but the relation is what makes it deterministic.
