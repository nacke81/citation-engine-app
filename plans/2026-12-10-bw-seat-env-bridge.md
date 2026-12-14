# Plan: Verify bridge reads the seat login from bw-seat.env; log the vault reason code (t_559f5bfe)

Cites lesson `docs/lessons/2026-12-10-a-type-name-is-not-a-reason-and-silence-is-not-a-health-check.md` (latest at start): a log line that says only "failed" hides the cause. Same here: every vault check failed in under 1 s since 12/07 and the log never said `credentials-unavailable`.

## Items
1. `job/verify_bridge.cmd`: drop `set BW_ENV_FILE=!HERMES_HOME!\.env`. The helper's `seatLoginFile()` then picks `<HERMES_HOME>\bw-seat.env` (legacy `.env` only when it is absent). Fix the line 4 comment. No credential copied or echoed.
2. Other pins: grep found one more reader of the old location, `signin_send.creds_available` (BW_ENV_FILE else HERMES_HOME\.env only). Same fallback order as the helper: BW_ENV_FILE, else bw-seat.env if it exists, else .env. No other launcher sets BW_ENV_FILE.
3. `Runtime.login_username` records the helper's `reason=<code>` (allowlist of the helper's own codes, else `other`) in `rt.vault_reason`; `VaultCheck` keeps it; the failure log lines end with `reason=<code>`. Read ok but wrong address: `username-mismatch`; no username: `no-username`. Never the username.
4. Tests (tests/verify_agent_test.py + tests/verify_bridge_test.py + signin test): cmd sets no BW_ENV_FILE; creds_available true with a bw-seat.env-only HERMES_HOME and false with neither; reason code logged for credentials-unavailable, an unknown code becomes `other`, an email in stderr never reaches the log.
