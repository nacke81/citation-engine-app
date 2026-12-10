# Plan: Verify bridge: real error class in the log, offline alert after 3 dead passes, no send run for a stale request (t_6e1f9668)

Cites lesson `docs/lessons/2026-11-30-unknown-cost-is-not-free.md` (latest at start): a missing fact must default to the refusing value. Here: "the portal did not answer" is not "nothing to do". A pass that could not reach the portal is counted, not silently logged as a type name, and a request whose age we can read as past the window is refused, not started.

## Items
1. `verify_bridge.reason(e)`: walks the exception chain (PortalWriteError wraps the real error as `__context__`) and returns a short allowlisted class: `HTTPError 503`, `URLError getaddrinfo`, `URLError timeout`, `URLError refused`, `URLError reset`, `URLError ssl`, else the type name. Never `str(e)`, never a body, never the key. Used at every site that logged only `type(e).__name__` for a portal call (`_rpc`, sweep list x2, deferred list, first-use list, first-use cards).
2. Pass watcher: `run_pass` wraps the portal in `_Watch`, which counts calls that failed for a network reason (not HTTPError: an HTTP answer means the portal is reachable) and calls that answered. A pass with failures and zero answers is an unreachable pass. State file `logs/verify-bridge-outage.json` = `{consecutive, since, alerted}`. 3 unreachable passes in a row -> ONE card (`Verify bridge offline: portal unreachable since <local time>`, assignee nacke-media, board nacke-media, same `card_argv` shape, idempotency key `verify-bridge-offline:<since>`). `alerted` is set only when the card was filed, so a failed card is retried next pass; the key stops a duplicate. First answered pass after an outage logs `portal reachable again after N passes since <since>` and clears the file. A pass with no portal call at all leaves the state alone.
3. `dispatch` refuses to start a send run for a request whose `requested_at` is >= `SWEEP_AFTER_S` old: it closes it through the same sweep close path (finish could_not_start/timeout + the VERIFY NOW card + disarm) and logs it, before the fence read and before `start_send`. Sweep body is extracted to `_close_stale` so both callers share it.

## Tests (tests/verify_bridge_offline_test.py, new CI step)
Real `portal.Portal` with a fake opener (no network, no live portal sweep).
- Reason class: DNS (gaierror), timeout, 503 with a body containing the key and a code, refused; log text has class and no key / body / url.
- 3 passes with a dead opener: no card after 1 and 2, exactly one after 3, still one after 5; title and assignee; state file survives a new process (re-read). Recovery logs once and clears. A card-runner failure on pass 3 retries on pass 4 and still lands one. HTTP 500 passes never count. Mixed pass does not count. Control: a reachable pass in the middle resets the count.
- Stale claim (20 min old) -> no spawn, finished could_not_start/timeout, card filed; control: 5 min old request still spawns.
- Existing `verify_bridge_test.py` stays green.

## Not
No live portal call, no sweep, no Directory traffic, no scheduled-task edit. After merge: fast-forward the runtime clone.
