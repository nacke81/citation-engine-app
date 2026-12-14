# A type name is not a reason, and silence is not a health check (t_6e1f9668)

- On 12/10 the PC lost DNS for 23 minutes. The bridge logged `PortalWriteError` on every pass and nobody was told. A wrapper type hides the cause; `PortalWriteError` is what the portal client raises for DNS, a timeout and a bad request alike. Log a short allowlisted class from the wrapped cause (`URLError getaddrinfo`, `HTTPError 503`), never `str(e)`.
- `urllib.error.URLError` keeps its socket error in `.reason`, not `__cause__`. Walk both or the class comes out as bare `URLError`.
- An HTTP status is an answer. Only calls that got no answer count toward "unreachable", or a portal 500 would page as an offline box. A pass where anything answered resets the count.
- A watcher that alerts must retry its own failure: mark `alerted` only after the card was filed, and let the idempotency key stop the duplicate.
- A claim can come back long after the click. Check the row's own age before starting work for it; the sweep that ran earlier in the pass could not see a row that did not yet exist.
- A new optional argument that defaults to the real clock changed old tests that pass fixture timestamps from last month; they must pass their fixture `now`.
