# Plan: the site guard cools the plain route and the Chrome route separately (t_1e47883f)

Latest lesson read: docs/lessons/2026-12-29-an-answer-nobody-reads-is-a-second-request.md (every path that causes the side effect needs the guard; grep every caller before writing "at the entrypoint"; a fixture invented to look like the thing is not the thing). Applied here: every caller of `SiteGuard.reserve` / `wall` is listed and given a route (table in the handoff), and the weekly-shape test drives the real `guard_fetchers` wrapper plus the real `discover` hard-negative loop shape, not a helper.

Problem: Cloudflare blocks the plain read of yellowpages.com / superpages.com on the first read of the weekly run. `wall()` sets one domain-wide cooldown, so every later Chrome read is refused, the two hard negatives are `couldnt`, `hard_negative` fails, Proof and the chart point are held (7 of 8 Sundays). Chrome passes the same pages.

Design (decisions 1-10 of the card, not re-decided):
1. `sitegate.wall(domain, reason, url, row, route=None)`: scope `plain` only for route `plain` and a reason that is not a quota page and not a 429; everything else scope `all`. Ledger keeps `cooldown_until` (all) and adds `cooldown_plain_until` (plain). Same end time (next local 00:05). One log line per new cooldown with `route` and `scope`. A scope-all wall while a plain cooldown stands sets `cooldown_until` and logs; a plain wall under a standing all-cooldown or plain-cooldown is a no-op.
2. `reserve(domain, key, route=None)`: `cooldown_until` refuses all; `cooldown_plain_until` refuses `plain` and `None`, grants `chrome`; plain refusal returns `scope: "plain"` and "plain route" in `why`. Gap, cap and SAME_READ_S untouched, per domain across routes.
3. `guard_fetchers`: route "plain" for HttpFetcher, "chrome" for ChromeFetcher, passed to reserve and wall.
4. Recheck: `guarded` passes route to reserve/wall; limited Page carries `limited_scope`; `get_page` treats a plain refusal with scope plain as not final (Chrome is tried); scope all and quota stay final. `_limited` and `proof.recheck_verdict` pass the route that produced the final page (`how`), none when unknown.
5. Other call sites get the route the read really uses (Chrome page: map boxes, own-search, build_proof) or none (verify_send: transport unknown at the call).
6. `discover.py` hardneg row stores `err` (Result err or None). `judge.hard_negative_ok` unchanged.
7. Tests: new `tests/sitegate_route_test.py` (A1-A10), added to CI beside `sitegate_test.py`. A11-A13 are probe runs on copies / scratch env.

Hard no kept: no Directory traffic, no runtime clone edit, no live ledger, no merge, no change to gap/cap/cooldown end/judge/weekly_metrics, no edit of check S2.
