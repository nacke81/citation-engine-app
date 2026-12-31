# Profile before you guess the slow part

The QA note guessed that the shrink loop re-measured the whole argv and that caps came too late. A 30-second cProfile run said otherwise: 99% of 24 s was one regex (`_EMAIL`) that is quadratic on a long run of address characters with no `@`. Capping fields first would have left the quadratic term inside a single clean and kept the build slow.

Rule: run the profiler on the slow input before choosing the fix. For a regex over untrusted text, do not restart it at every character, and add a test that feeds it a long run with no match. A lookbehind is not a safe anchor: it reads the original string, while re.sub restarts after each match, so adjacent matches change. Write the linear scan, then prove it equal to the old regex with a sweep over short strings of the risky alphabet (two matches need about 16 chars) before claiming same output.

Also: a timing test needs fields that differ per row, or a cache hides the cost; and its bound must sit well above the measured time (here 5 s against 0.3 s).
