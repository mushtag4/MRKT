# MRKT — P8-T1.4-B Step 3.2 / Step 2.2.1: Rate Limiting Acceptance Matrix

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Date:** 2026-12-18  
**Status:** APPROVED (Reconciled 2026-12-18; previously `STEP 2.2.1 — FINAL REVIEW — AWAITING OWNER APPROVAL`, explicitly approved by project owner)

---

## Acceptance Test Matrix (`TC-RL-01` – `TC-RL-84`)

| Test ID | Scenario | Expected Outcome |
|---|---|---|
| `TC-RL-01` | Redis healthy: requests within limit for `user_id` | Allowed (`201` for `challenge`/`verify`; `200` for `list`/`unlink`/`balance`) |
| `TC-RL-02` | Redis healthy: exceeding limit for each endpoint | `429` with `Retry-After >= 1` and `code="RATE_LIMITED"`; downstream RPC/DB not called |
| `TC-RL-03` | Concurrent burst against Redis Lua limiter | Atomic Lua script allows exact `limit` requests; excess requests receive `429` |
| `TC-RL-04` | User isolation (`User A` throttled, `User B` unaffected) | `User A` gets `429`; `User B` succeeds (`201`/`200`) |
| `TC-RL-05` | FastAPI Auth/RBAC order relative to FastAPI user limiter (Nginx is external) | Inside FastAPI, anonymous (`401`) and `ANALYST`/`VIEWER` (`403`) are rejected before user-based Rate Limiter runs |
| `TC-RL-06` | Redis unavailable (`ConnectionError`): fallback activates per worker | Switches to in-memory limiter; enforces conservative `fallback_per_worker_limit` (`429` + `Retry-After`) |
| `TC-RL-07` | Unknown worker count configuration | Uses predefined conservative fallback limit; never auto-raises limit |
| `TC-RL-08` | Zero PostgreSQL usage during Redis outage | `0` DB writes/queries for rate limiting when Redis is down |
| `TC-RL-09` | Redis transition: Healthy -> Unavailable -> Recovered | Limiter stays active through outage and cleanly enters Recovery Grace Period -> Redis on recovery |
| `TC-RL-10` | Transition safety (no counter migration) | Recovery does not corrupt counters or claim cross-store sync |
| `TC-RL-11` | Sensitive data redaction in `429` responses & logs | No Redis keys, `JWT`, `nonce`, `signature`, or wallet addresses in `429` body or logs |
| `TC-RL-12` | Nginx IP rate limiting (production config) | Burst from single IP returns `429` at proxy before reaching FastAPI |
| `TC-RL-13` | Nginx untrusted headers & `X-Forwarded-For` | Client-supplied `X-User-Id` and untrusted `X-Forwarded-For` ignored unless from configured trusted proxy |
| `TC-RL-14` | Nginx NAT / shared IP tolerance | Multiple users behind one NAT IP operate within IP allowance higher than per-`user_id` limit |
| `TC-RL-15` | Recovery Grace Period (`>= 60s` parallel check) | After Redis recovers, both Redis and In-Process limiters are checked; allowed only if BOTH allow |
| `TC-RL-16` | Outage memory counters remain active during Recovery Grace Period | User throttled in memory during outage remains constrained during grace period even if Redis has `0` prior entries |
| `TC-RL-17` | Staggered worker recovery (Worker 1 recovered, Worker 2 still down) | Worker 1 runs Grace Period (Redis + In-Process); Worker 2 continues In-Process without failing |
| `TC-RL-18` | Worker restart during Recovery Grace Period | Restarted worker loses local memory gracefully while Redis continues enforcing; no distributed guarantee claimed for local state |
| `TC-RL-19` | Repeated Redis flapping (outage -> recovery -> outage) | Re-entering outage and recovering again resets `grace_until = now + 60s` cleanly |
| `TC-RL-20` | Redis Lua internal error (`ResponseError` / script bug) | Fails closed (`503`/`500`), does **not** fall back to In-Process or bypass rate limiting |
| `TC-RL-21` | Redis `TimeoutError` / `BusyLoadingError` | Treated as `Redis unavailable` -> cleanly triggers In-Process Fallback |
| `TC-RL-22` | `deque` expired-timestamp cleanup | Expired timestamps are pruned via `popleft()` on check; remaining count reflects active window only |
| `TC-RL-23` | Inactive user key eviction from memory | Keys with empty `deque` after window expiry are removed from in-memory dict |
| `TC-RL-24` | In-memory `MAX_IN_PROCESS_KEYS` cap enforced | Exceeding key cap triggers expired/empty eviction or fail-closed rejection; memory never grows unboundedly |
| `TC-RL-25` | Exact `Retry-After` calculation | Computed from oldest active request in window using Redis `TIME`, rounded up (`ceil`) to integer seconds `>= 1` |
| `TC-RL-26` | Redis key TTL & rejected-request non-recording | Every Redis key has maintained `PEXPIRE` TTL, and `429`-rejected requests are **not** added to the `ZSET` |
| `TC-RL-27` | Nginx `429` before FastAPI Authentication | Excess unauthenticated requests from an IP receive `429` from Nginx before reaching FastAPI |
| `TC-RL-28` | FastAPI Authentication before User Rate Limiter | Unauthenticated / invalid-JWT requests inside FastAPI return `401` before user rate-limit lookup |
| `TC-RL-29` | Redis ZSET unique members (`uuid4`) & Lua `TIME` boundary | Concurrent same-ms requests create distinct ZSET members (never overwrite); `ZREMRANGEBYSCORE "-inf" (now_ms - window_ms)` prunes exact boundary |
| `TC-RL-30` | Grace Period: In-Process rejects **before** Redis is called | When In-Process limit is reached during grace, returns `429` immediately with `0` Redis Lua calls and `0` Redis ZSET additions |
| `TC-RL-31` | Grace Period: Redis rejects **after** In-Process tentative reservation | Local `reservation_id` is rolled back from `deque`; rejected request is NOT recorded in Redis ZSET or local `deque` |
| `TC-RL-32` | Grace Period: concurrent requests cannot bypass either limiter | Parallel requests under grace serialize local reservation via `threading.Lock` and atomic Redis Lua; neither limit is exceeded |
| `TC-RL-33` | Active user keys cannot be evicted at `MAX_IN_PROCESS_KEYS` cap | When all stored keys have active timestamps and cap is reached, new user fails closed; existing active user counters remain intact |
| `TC-RL-34` | Endpoint FastAPI `Depends(...)` ordering (not global middleware) | Limiter dependency evaluates strictly after `Depends(require_roles(...))` on each TON wallet endpoint |
| `TC-RL-35` | `DELETE /api/v1/wallets/ton/{wallet_id}` rate-limit behavior | Within limit unlinks (`200`); above limit returns `429` and leaves `is_active=True` in DB |
| `TC-RL-36` | `HEALTHY` state does not apply stricter fallback limit | Requests up to Redis primary limit (`10`/`20`/`30`) succeed (`201`/`200`) without triggering `3`/`4`/`10` fallback cap |
| `TC-RL-37` | `UNAVAILABLE` state applies In-Process fallback only | Local reservation active; Redis bypassed; enforces conservative per-worker fallback limit |
| `TC-RL-38` | `RECOVERY_GRACE` state applies both Redis and In-Process | First successful Redis probe starts `60s` grace; allowed only if BOTH Redis and In-Process permit |
| `TC-RL-39` | `RECOVERED_STABLE` requires post-grace Redis Lua proof | After `grace_until` elapses on `time.monotonic()`, time alone does NOT transition state; first request still takes one local reservation and runs Redis Lua, transitioning to `RECOVERED_STABLE` (`HEALTHY`, `state_generation += 1`) only after Redis Lua succeeds |
| `TC-RL-40` | Repeated availability failures during grace reset state | New `ConnectionError`/`TimeoutError`/`BusyLoadingError` during `RECOVERY_GRACE` returns worker to `UNAVAILABLE` and resets `grace_until` on next recovery |
| `TC-RL-41` | Redis 7.0+ requirement & Lua `TIME` + write compatibility | Verified on Redis 7+ runtime; `redis.call("TIME")` + `ZREMRANGEBYSCORE`/`ZADD`/`PEXPIRE` executes cleanly |
| `TC-RL-42` | Non-availability `RedisError` (e.g. `ResponseError`) fails closed | Does NOT trigger `UNAVAILABLE` fallback; returns fail-closed `503`/`500` |
| `TC-RL-43` | `time.monotonic()` used for local timestamps & grace period | Backward/forward wall-clock jumps do not prematurely expire local `deque` entries or `RECOVERY_GRACE` |
| `TC-RL-44` | First request detecting Redis outage while `HEALTHY` | Transitions to `UNAVAILABLE`, checks In-Process limiter for that same request (never bypasses), and records at most 1 local entry |
| `TC-RL-45` | First outage-detecting request when local limit or key cap is full | Returns `429` (`Retry-After`) if local limit full, or `503` if `MAX_IN_PROCESS_KEYS` full — never allows unthrottled pass |
| `TC-RL-46` | Concurrent state transitions & local reservation | Parallel requests transitioning `HEALTHY -> UNAVAILABLE` or `UNAVAILABLE -> RECOVERY_GRACE` serialize cleanly under short `threading.Lock` without double-recording |
| `TC-RL-47` | Lock is never held during Redis network I/O | Slow/hanging Redis call does not block `threading.Lock` for other in-process checks |
| `TC-RL-48` | `DELETE /api/v1/wallets/ton/{wallet_id}` contract alignment | Returns `200 OK` within limit (matching `PHASE-08-P8-T1.4-DESIGN.md`, `STEP-3.1-API-CONTRACTS.md`, and `ton_wallets.py:272`) and `429` above limit |
| `TC-RL-49` | Configurable `probe_interval_seconds` (default `5.0s`) respected | Requests arriving before `next_probe_at` during `UNAVAILABLE` do not call Redis |
| `TC-RL-50` | Probe storm prevention (`probe_in_flight`) | Multiple concurrent requests arriving when `now_mono >= next_probe_at` elect **only 1** Probe Leader |
| `TC-RL-51` | Failed Probe keeps `UNAVAILABLE` | Probe Leader hitting Redis outage resets `next_probe_at`, keeps `state = UNAVAILABLE`, and is governed by In-Process |
| `TC-RL-52` | Successful Probe starts `RECOVERY_GRACE` | `UNAVAILABLE -> RECOVERY_GRACE` (`grace_until = now_mono + 60.0`) occurs only after independent Redis Health Probe (`PING`) succeeds |
| `TC-RL-53` | Probe Leader user request governed strictly by In-Process during `UNAVAILABLE` | Probe Leader's own request obeys In-Process (`allow`/`429`) regardless of `PING` probe outcome; zero double-recording |
| `TC-RL-54` | `threading.Lock` compatibility with sync `def` endpoints | Concurrent thread-pool requests safely serialize state & `deque` without race corruption |
| `TC-RL-55` | Async event loop not blocked | Structural check confirms sync `def` routes/dependencies (direct `async def` lock usage N/A), and concurrent ASGI requests do not stall event-loop ticks |
| `TC-RL-56` | Linearization Point in A / B / C concurrency trace | Request A (in `UNAVAILABLE`) uses In-Process only; Request B (`PING` succeeds) transitions to `RECOVERY_GRACE`; Request C uses both |
| `TC-RL-57` | Request linearized in `RECOVERY_GRACE` then Redis fails | Transitions to `UNAVAILABLE` in Lock #2 and keeps its single local reservation |
| `TC-RL-58` | Zero double-recording in In-Process `deque` | Across all outage, probe, and grace transitions, any single request records at most `1` entry in `deque` |
| `TC-RL-59` | Independent Health Probe consumes zero user quota & writes no `ZSET` | Probe executes read-only `PING` only; `ZCARD` across all user keys remains unchanged and no dummy request is added |
| `TC-RL-60` | Redis `429` does NOT trigger `RECOVERY_GRACE` | Rate-limiter `429` is never used as a recovery probe; only an independent `PING` probe triggers transition out of `UNAVAILABLE` |
| `TC-RL-61` | Only healthy `PING` returning `True` starts `RECOVERY_GRACE` | Failed/false `PING` keeps `state = UNAVAILABLE`; only healthy `PING` sets `state = RECOVERY_GRACE` and `grace_until = now_mono + 60.0` |
| `TC-RL-62` | Probe timeout / unexpected exception resets `probe_in_flight = False` | Explicit bounded `probe_timeout_seconds` (`<=` Redis timeout) and `finally` block restore `probe_in_flight = False` on timeout or unexpected exception without hanging Probe Leader |
| `TC-RL-63` | Unexpected internal exception does NOT trigger fallback | Internal bug / `ResponseError` in limiter fails closed (`503`/`500`), logs safely without secrets, and never transitions `HEALTHY -> UNAVAILABLE` |
| `TC-RL-64` | Concurrent `RECOVERY_GRACE` requests on returning outage | Multiple parallel grace requests failing Redis each keep their single Phase 1 local entry (no double-recording) and transition worker to `UNAVAILABLE` |
| `TC-RL-65` | Pre-outage in-flight Redis calls during `RECOVERY_GRACE` | Concurrent requests already calling Redis before first outage detection handle availability failure safely, never bypass limiter, and never hold lock during Redis I/O |
| `TC-RL-66` | Event-loop guard against future `async def` blocking lock usage | Test asserts all 5 TON wallet endpoints and rate-limit dependencies remain sync `def` (`not inspect.iscoroutinefunction(...)`), preventing unguarded `threading.Lock` waits on the event loop |
| `TC-RL-67` | `HEALTHY` race (`A` fails to `UNAVAILABLE`, `B` returns stale Redis success) | `A` and `B` capture `state_generation = g` in `HEALTHY`; `A` transitions to `(UNAVAILABLE, g + 1)`; `B`'s stale Redis success detects `g != g + 1`, never reverts `UNAVAILABLE` or starts `RECOVERY_GRACE`, never re-calls Redis, and enforces `UNAVAILABLE`'s single In-Process check |
| `TC-RL-68` | Stale Redis success never replaces `PING` probe for recovery | Worker remains `UNAVAILABLE` after stale `HEALTHY` Redis success (`g != g + 1`); only current-epoch Probe Leader succeeding on `PING` can enter `RECOVERY_GRACE` |
| `TC-RL-69` | Stale Redis availability error re-evaluates current state instead of old state | Slow `ConnectionError`/`TimeoutError` from old `captured_gen` never mutates `state`/`state_generation` and re-evaluates current state under `threading.Lock` rather than blindly applying old-state fallback |
| `TC-RL-70` | Grace-exit time-only non-transition & verified exit (`grace_until` elapsed) | After `60s` passes, worker stays `RECOVERY_GRACE` until Redis Lua succeeds; local reservation applies on verification request, and next request runs Redis-only after `RECOVERED_STABLE` |
| `TC-RL-71` | Redis failure on `grace_until` expiration request (zero double-recording) | First post-`grace_until` request hitting Redis outage transitions `RECOVERY_GRACE -> UNAVAILABLE` (`state_generation += 1`) and retains its single Phase 1 local entry (never records twice) |
| `TC-RL-72` | Concurrent post-`grace_until` race (outage vs. stale Redis success) | Concurrent post-grace request `R1` fails to `(UNAVAILABLE, g + 1)` with 1 local entry; sibling `R2` finishing with stale Redis success sees `g != g + 1` and cannot move to `RECOVERED_STABLE` |
| `TC-RL-73` | Stale `ConnectionError` returns after worker recovered to newer `HEALTHY` epoch | `captured_gen != state_generation` while `current_state == HEALTHY` never applies local fallback alone; releases lock and re-executes Redis Lua on current `HEALTHY` epoch |
| `TC-RL-74` | Retry Redis Lua without double-recording or score mutation | Per-request unique `member` UUID is reused with Lua `ZSCORE` short-circuit + `ZADD NX`: both `ZCARD` and original `ZSCORE` remain unchanged (not relying on `ZCARD` alone) |
| `TC-RL-75` | Stale `ConnectionError` returns while `current_state == RECOVERY_GRACE` | Re-evaluates `RECOVERY_GRACE` under lock, enforces **both** In-Process (`<= 1` local entry) and current-epoch Redis Lua, and never allows on In-Process alone |
| `TC-RL-76` | Stale `ConnectionError` returns while `current_state == UNAVAILABLE` | Applies In-Process limiter **once** only (reuses existing `local_reservation_id` if present, zero second local entry), without calling Redis Lua or changing `state_generation` |
| `TC-RL-77` | Bounded retry cap (`MAX_GENERATION_RETRIES = 2`) exhaustion fails closed | If `state_generation` keeps changing beyond retry cap without safe resolution, tentative `local_reservation_id` is rolled back and `503 SERVICE_UNAVAILABLE` is returned (no unbounded loop or bypass) |
| `TC-RL-78` | Stale Redis `allow` / `429` handling during re-evaluation | Never re-calls Redis Lua or mutates state; stale `429` rejects and rolls back local reservation; stale `allow` satisfies current-state rule (`HEALTHY` allow, or `RECOVERY_GRACE`/`UNAVAILABLE` single local check) with zero double-recording |
| `TC-RL-79` | Lua succeeds on Redis then response drops (`TimeoutError`) | Attempt 1 records `member` at `ZCARD == limit` before `TimeoutError`; retry under `HEALTHY`/`RECOVERY_GRACE` detects `ZSCORE != nil` and returns idempotent `allow` without incrementing `ZCARD` or rejecting its own slot |
| `TC-RL-80` | Retry with same `member` preserves original `ZSCORE` (not `ZCARD` alone) | After Redis `TIME` advances between Attempt 1 and Attempt 2, Lua `ZSCORE` short-circuit skips `ZADD`; asserts **both** `ZCARD` unchanged **and** `ZSCORE(key, member) == score_orig` (preserving `Retry-After` & window aging) |
| `TC-RL-81` | `member` absent after Attempt 1 failure — safe re-evaluation | When Attempt 1 failed before writing `member` (`ZSCORE == nil`), Attempt 2 evaluates `ZCARD < limit` atomically (`ZADD NX` inserts at current `now_ms` if allowed, or returns `429` if window is already full) |
| `TC-RL-82` | `member` expires (`>= window_ms`) between Attempt 1 and Attempt 2 | `ZREMRANGEBYSCORE` prunes expired `member` so `ZSCORE == nil`; Attempt 2 safely re-evaluates current window (`ZADD NX` with fresh `now_ms` if `count < limit`, or `429` if window full) without bypassing `limit` |
| `TC-RL-83` | Retry concurrency with sibling requests under full window | While Attempt 1 (`member`) timed out at full window, concurrent sibling requests get `429` / fill slots; concurrent Attempt 2 preserves `ZSCORE(member)`, keeps `ZCARD <= limit`, and never permits an excess request |
| `TC-RL-84` | Repeated `TimeoutError` exhausting retries fails closed `503` | When prior Timeout outcome remains unverified across `MAX_GENERATION_RETRIES = 2` in `HEALTHY`/`RECOVERY_GRACE`, tentative local reservation is rolled back and `503 SERVICE_UNAVAILABLE` is returned (never optimistic allow) |
