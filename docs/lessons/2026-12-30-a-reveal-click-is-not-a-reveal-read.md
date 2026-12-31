# A reveal click is not a reveal read

What happened: Localstar hides its phone behind a "Show phone" button. recheck clicked it, waited a flat 1.5 s, read the page and saw the phone still masked, because the page's own POST answers slower than that. The row read `nap-incomplete` (gap phone) for a listing that was live and correct, so its 2027-01-06 "if recheck shows the phone, go live" rule could never pass.

Rule: after a click that is meant to change the page, wait for the page to change, bounded (6 s here), and then read. A flat sleep is a guess about someone else's server. Do not widen the parser to make up for a missed read: a masked prefix (`(270) 5` + bullets) is four digits and proves nothing, so it stays a gap. If the reveal fails the verdict stays `nap-incomplete`, never a match and never a mismatch.

How to test it: a saved copy of the page plus a mocked answer that arrives late (init script delays the page's own fetch, so the reader's waits are not frozen). Cases: late reveal, 403, wrong number, masked text alone. Also a fake page with a simulated clock so CI without Chromium still runs them. Mutants: cut the wait back to 1.5 s, let the masked prefix match; each goes red.

Also learned: a route handler that sleeps freezes the Playwright thread, including the reader's own waits, so the "slow server" must be slow inside the page.
