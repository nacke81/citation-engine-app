# A wall on one route is not a wall on every route

What happened: the weekly run reads a Directory twice, a plain GET first and a real Chrome second. Cloudflare blocks the plain GET of yellowpages.com and superpages.com and passes Chrome. The site guard (PR 81) kept ONE cooldown per domain, so the plain wall closed the Chrome read too. The two hard negatives became `couldnt`, the `hard_negative` guard failed, Proof and the weekly chart point were held, 7 Sundays of 8. The same coupling hid listings on dexknows, cybo and chamberofcommerce.

Rule: a cooldown needs the same key as the thing that was blocked. The block is a fact about (site, transport), not about the site. A wall seen on the plain route cools the plain route; a wall seen on Chrome, a quota page or a 429 is a statement about the site and cools every route. When the transport is not known, the guard is never looser than before (route none = old behaviour).

How to test it: drive the real wrapper (`guard_fetchers`) and the real `discover_all` loop with fake transports in the exact weekly shape (plain = Cloudflare text, Chrome = the page), then count requests per domain and route; the same shape with Chrome walled too proves the guard still closes everything. Mutants: pass no route in the wrapper, or make a plain refusal final again; the suite must go red.

Also learned: a guard refusal and a failed read looked the same in `rows.jsonl` (both `couldnt`), which is why 7 Sundays of this took a diagnosis card to find. The hardneg row now stores `err`, so the next one reads straight from the row. A guard that blocks a check which gates a chart point must leave a trace of WHICH block it was.
