# Plan, round 2: guard per route, review round 1 fixes (t_1e47883f)

Latest lesson read: docs/lessons/2026-12-30-a-wall-on-one-route-is-not-a-wall-on-every-route.md (a field added on the save side must come back on the replay side; a decision with several call sites needs one behavioural check per site, not one source-text grep). Applied here.

Fixes (review comment 979, sitegate.py behaviour unchanged):
1. `PageStore.replaying` restores `limited_scope` from the saved file; a file with no such key keeps today's meaning (a limited page is final). Tests: live run with plain cooled + PageStore then replay = same verdict and via; legacy file with `limited` and no `limited_scope` replays rate-limited and Chrome file is not read.
2. Tests pin the route on both search-page `_limited` calls (bbb.org search, `search_url_for` search): Chrome search page is Cloudflare text -> rate-limited, one wall line route chrome scope all, both routes refused.
3. Test drives `build_proof.main` challenge branch with fakes; wall line route chrome scope all.
4. A8 asserts exact Chrome counts per domain (4) and each hard-negative URL requested once, on Chrome.
5. Own-search check becomes behavioural (real `D.own_search_box`, fake ctx, sentinel `new_page`).
6. PR body gets `App: citation-engine` as its first line before the push.

Hard no kept: no Directory traffic, no runtime clone, no live ledger, no merge, S2 untouched, one push, no force.
