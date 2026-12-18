# MRKT — P8-T1.4-B Step 3.2 / Step 2.2.1: TON Wallet Rate Limiting Design

**Project:** MRKT  
**Baseline Commit:** `4860729`  
**Document Type:** Final Design Revision (NO IMPLEMENTATION)  
**Date:** 2026-12-18  
**Status:** APPROVED (Reconciled 2026-12-18; previously `STEP 2.2.1 — FINAL REVIEW — AWAITING OWNER APPROVAL`, explicitly approved by project owner)

---

## 1. Current State Assessment
- `backend/app/modules/auth/rate_limit.py` implements `LoginRateLimiter` (Redis `ZSET` pipeline for login attempts only; no Lua atomicity, no `Retry-After`, no in-process fallback).
- No global Rate Limiting middleware or Nginx configuration exists in the repository.
- All 5 `/api/v1/wallets/ton/*` endpoints are protected by `require_roles("ADMIN", "OPERATOR")` (`auth/dependencies.py`).

---

## 2. Layer & FastAPI Dependency Ordering

1. **External Layer — Production Nginx IP Limiter (`$binary_remote_addr`):**
   - Executes **before** requests reach FastAPI; therefore Nginx may return `429` even for unauthenticated requests.
   - Never trusts client-supplied `X-User-Id` or unverified JWT headers, and never trusts `X-Forwarded-For` unless `set_real_ip_from` / `real_ip_header` is configured for a trusted proxy.
   - Set higher than per-`user_id` limits to tolerate multiple legitimate users behind a shared NAT IP.
2. **FastAPI Authentication & RBAC (`Depends(require_roles("ADMIN", "OPERATOR"))`):**
   - Runs **first inside FastAPI**, verifying JWT and role (`401`/`403`).
3. **Endpoint-Level FastAPI Rate Limiter (`Depends(...)`, NOT Global Middleware) & Lock Decision:**
   - **Code-Verified Endpoint Type (`backend/app/api/v1/ton_wallets.py`):** All 5 endpoints (`create_ton_proof_challenge`, `verify_and_link_ton_wallet`, `list_linked_ton_wallets`, `unlink_ton_wallet`, `get_linked_ton_wallet_balance`) and their dependencies (`require_roles`, `get_db`, synchronous `redis.Redis`) are **synchronous `def`** functions executed by FastAPI in **AnyIO's worker thread pool** (not directly on the async event loop).
   - **Lock Decision (`threading.Lock` — Confined to Sync Thread-Pool Execution):** Because all 5 routes and their rate-limiter dependencies run inside AnyIO's worker thread pool and share per-worker memory across threads, `threading.Lock` is used to synchronize in-memory state (`state`, `grace_until`, `next_probe_at`, `probe_in_flight`, `deque`), and is **never** held during Redis, TON RPC, or any network I/O. Lock acquisition **must remain strictly confined to synchronous `def` routes/dependencies**; any future `async def` dependency or direct event-loop call **must not** perform blocking waits on `threading.Lock` (it must delegate via `anyio.to_thread.run_sync` or use an async-native lock). In Step 2.2.2, a structural test must assert that the TON wallet endpoints/limiter dependencies remain sync `def` (making direct `async def` lock contention **N/A** on the current execution path) alongside an ASGI concurrent-tick check proving worker-thread lock usage does not stall the event loop.
   - Implemented as a **per-endpoint FastAPI dependency** evaluated **after** `require_roles("ADMIN", "OPERATOR")` and **before** expensive operations (BOC/Ed25519 verification, PostgreSQL writes, TON RPC calls).

---

## 3. Redis Primary Limiter (Redis 7.0+ Required, Atomic Lua + `TIME` + Unique Members)

- **Redis Version Requirement (`Redis >= 7.0`):** Because the atomic Lua script calls `redis.call("TIME")` before write commands (`ZREMRANGEBYSCORE`, `ZADD`, `PEXPIRE`), this design **explicitly requires Redis 7.0 or newer** (relying on Redis 7+ effects replication semantics). Both runtime and test environments must run Redis 7+; compatibility with Redis `< 7.0` is **not** claimed.
- **Key Format:** `mrkt:wallets:ton:rl:{operation}:{user_id}` (`user_id` from verified JWT only; no `nonce`, `signature`, `address`, or `JWT`).
- **Unique ZSET Members & True Score-Preserving Idempotency:**
  - Every request generates one cryptographically unique member (`member = uuid.uuid4().hex`), **never** the timestamp alone, so concurrent requests in the same millisecond never collide.
  - **Why Plain `ZADD` + `ZCARD` Is Insufficient:** Re-executing plain `ZADD key now_ms member` on retry after a lost response/timeout does not increase `ZCARD`, **but silently overwrites the member's score to `now_ms`**. That corrupts sliding-window aging, shifts expiration time, and distorts `Retry-After` (`ZRANGE ... WITHSCORES`). Therefore, **`ZCARD` stability alone is NOT sufficient proof of idempotency** — true idempotency requires preserving **both** `ZCARD` **and** the original admission `ZSCORE(key, member)`.
- **Authoritative Clock (`redis.call("TIME")`):** The atomic Lua script reads Redis server time (`t = redis.call("TIME")`; `now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)`) so window boundaries are immune to Python worker clock skew.
- **Exact Expiration Boundary (`ZREMRANGEBYSCORE`):**
  - `window_start_ms = now_ms - window_ms`
  - `redis.call("ZREMRANGEBYSCORE", key, "-inf", window_start_ms)` — removes entries with `score <= now_ms - window_ms` (age `>= window_ms`), leaving strictly active entries in `(now_ms - window_ms, now_ms]`.
- **Atomic Idempotent Decision, TTL & `Retry-After`:**
  1. **Check Existing Active Member First (`ZSCORE` Short-Circuit):** Immediately after `ZREMRANGEBYSCORE`, read `existing_score = redis.call("ZSCORE", key, member)`.
     - **If `existing_score` is present (non-nil):** The earlier attempt for this request already succeeded and remains active in the window. **Do NOT call `ZADD`** (preserving `existing_score` and original aging untouched), refresh `PEXPIRE key (window_ms + 5000)`, read `count = redis.call("ZCARD", key)`, and return `{1, math.max(0, limit - count), 0}` — even if `count == limit` due to subsequent traffic or Attempt 1 itself filling the cap.
     - **If `existing_score` is `nil`:** Either Attempt 1 never reached/wrote Redis, Attempt 1 was rejected (`429`), **or** the prior entry expired (`>= window_ms` elapsed and was pruned by `ZREMRANGEBYSCORE`). Proceed atomically against the current window:
  2. `count = redis.call("ZCARD", key)`
  3. If `count >= limit`: **do NOT add the rejected request to the `ZSET`**. Read oldest entry `ZRANGE key 0 0 WITHSCORES`, compute `retry_after = math.max(1, math.ceil((oldest_score_ms + window_ms - now_ms) / 1000))`, and return `{0, 0, retry_after}`.
  4. If `count < limit`: execute `redis.call("ZADD", key, "NX", now_ms, member)` (`NX` provides command-level defense against overwriting an existing score) -> `PEXPIRE key (window_ms + 5000)` -> return `{1, limit - count - 1, 0}`.

---

## 4. Redis Error Handling (Explicit Allowlist Fallback vs. Fail-Closed)

- **Explicit Availability Allowlist Triggering `UNAVAILABLE` Fallback:** Only `redis.exceptions.ConnectionError`, `redis.exceptions.TimeoutError`, and `redis.exceptions.BusyLoadingError` trigger transition to `UNAVAILABLE` (In-Process Fallback).
- **Never Catch Broad `RedisError`:** Do **not** use a broad `except RedisError:` that would accidentally treat Lua `ResponseError` or data errors as `Redis unavailable`.
- **Errors That MUST Fail Closed (`Limiter internal error` — NO Fallback):**
  - Lua `ResponseError` (syntax/logic/type errors), serialization/data errors, and unexpected application exceptions must **fail closed** (`503 SERVICE_UNAVAILABLE` or `500`) without activating fallback or bypassing rate limiting.

---

## 5. In-Process Fallback Memory, `time.monotonic()` & Strict Non-Eviction of Active Keys

- **Local Clock (`time.monotonic()`):** All local In-Process `deque` timestamps and `RECOVERY_GRACE` duration measurements use `time.monotonic()` (immune to wall-clock/NTP jumps). Redis `TIME` remains the authoritative clock for Redis `ZSET` scores; timestamps from `time.monotonic()` and Redis `TIME` are **never** compared or migrated.
- **Structure & Thread Safety:** Protected by `threading.Lock`, storing `collections.deque[tuple[float, str]]` of `(monotonic_ts, reservation_id)` entries per `(operation, user_id)`.
- **Memory Management & Hard Key Cap (`MAX_IN_PROCESS_KEYS`, e.g. `10_000`):**
  - On each check, `popleft()` all entries with `ts <= now - window_seconds`.
  - Delete inactive `(operation, user_id)` keys whose `deque` becomes empty after pruning.
  - **Strict Active-Key Protection:** Evicting keys that contain **any active (non-expired) timestamps** is **explicitly prohibited**. Only expired/empty keys may be evicted.
  - If the store remains at `MAX_IN_PROCESS_KEYS` after pruning expired keys, **fail closed** (`503 SERVICE_UNAVAILABLE` / `429`) without creating a new key and without removing any active user's counters.
- **No PostgreSQL Fallback:** Zero DB writes/queries for rate limiting.
- **Multi-Worker & Restart Bounds:** Aggregate limit across $W$ workers can reach `fallback_per_worker_limit * W`. If $W$ is unknown, use predefined conservative per-worker limits (never auto-raise). Restarting a worker resets its local memory counters.

---

## 6. Per-Endpoint Policy (60s Sliding Window)

| Endpoint | Success Status | Operation | Redis Primary (`user_id`) | In-Process Fallback (`user_id` / worker) | Nginx IP Limit (Prod) |
|---|---|---|---|---|---|
| `POST /api/v1/wallets/ton/challenge` | `201` | `challenge` | `10 / 60s` | `3 / 60s` | `30 / 60s` |
| `POST /api/v1/wallets/ton/verify` | `201` | `verify` | `10 / 60s` | `3 / 60s` | `30 / 60s` |
| `GET /api/v1/wallets/ton/` | `200` | `list` | `30 / 60s` | `10 / 60s` | `60 / 60s` |
| `DELETE /api/v1/wallets/ton/{wallet_id}` | `200` *(verified in `PHASE-08-P8-T1.4-DESIGN.md`, `STEP-3.1-API-CONTRACTS.md`, and `ton_wallets.py:272`)* | `unlink` | `10 / 60s` | `3 / 60s` | `20 / 60s` |
| `GET /api/v1/wallets/ton/{wallet_id}/balance` | `200` | `balance` | `20 / 60s` | `4 / 60s` | `40 / 60s` |

- **HTTP `429` Behavior:** `Retry-After` integer header (`>= 1`) + `{"detail": {"code": "RATE_LIMITED", "message": "Too many requests. Please retry later."}}`; zero secrets/keys in body or logs.

---

## 7. Limiter State Machine & Recovery Grace Period (`>= 60s`)

### 7.1 States, `state_generation`, & Exact Transitions
- **Monotonic State Epoch (`state_generation`):** An integer counter (initialized to `0`) protected by `threading.Lock` alongside `state`, `grace_until`, `next_probe_at`, `probe_in_flight`, and `deque`. Every state transition increments `state_generation += 1` inside the lock.
- **No Stale-State Decisions:** Any Phase 2 result (Redis Lua or `PING` probe) carries the `captured_gen` read in Phase 1 (Lock #1). **Only** outcomes whose `captured_gen == state_generation` at Phase 3 (Lock #2) may mutate `state`, `state_generation`, `grace_until`, or `next_probe_at`. If `captured_gen != state_generation`, the request **must NOT** mutate state and **must NOT** make an allow/fallback decision based on the old state; instead it re-evaluates the **current** `(state, state_generation)` under `threading.Lock` (see Section `7.2` and `7.4`).

1. **`HEALTHY` (Initial & `RECOVERED_STABLE`):**
   - **Behavior:** **Redis limiter only.** Local In-Process reservation/limit is **NOT** applied (so users get the full Redis primary limit, not the stricter fallback limit).
   - **Transition:** On a qualifying Redis availability error (`ConnectionError`, `TimeoutError`, `BusyLoadingError`) matching `captured_gen == state_generation` -> transition to `UNAVAILABLE` (`state_generation += 1`).
2. **`UNAVAILABLE`:**
   - **Behavior:** **In-Process limiter only** (local reservation active using `time.monotonic()`). User requests never invoke Redis Lua while `UNAVAILABLE`.
   - **Transition:** Only when the independent Redis Health Probe (`PING`) succeeds with matching `captured_gen == state_generation` -> start `RECOVERY_GRACE` (`grace_until = time.monotonic() + 60.0`, `state_generation += 1`). A failed probe keeps `state = UNAVAILABLE`.
3. **`RECOVERY_GRACE` (`>= 60s`):**
   - **Behavior:** **Both** Redis and In-Process limiters apply (local reservation active); allowed **only if BOTH permit**. Counters are **not** migrated or synced to Redis.
   - **Transitions:**
     - If a qualifying Redis availability error occurs with `captured_gen == state_generation` -> immediately return to `UNAVAILABLE` (`state_generation += 1`; next recovery resets `grace_until = time.monotonic() + 60.0`).
     - **Verified Grace Exit (`time.monotonic() >= grace_until`):** Elapsed time alone does **not** prove Redis is healthy. After `grace_until` passes, requests still linearize in `RECOVERY_GRACE` (taking **one** local In-Process reservation in Lock #1) and execute Redis Lua; the worker transitions `RECOVERY_GRACE -> HEALTHY` (`RECOVERED_STABLE`, `state_generation += 1`, `grace_until = None`) **only** when a matching-generation Redis Lua call executes successfully without an availability error or internal `ResponseError`. If that Redis Lua call fails with a qualifying availability error (`captured_gen == state_generation`), the worker transitions to `UNAVAILABLE` (`state_generation += 1`) and retains that single Phase 1 local reservation (zero double-recording).

### 7.2 `HEALTHY` Outage Handling, Race Protection & Stale-Generation Re-Evaluation
- **Single-Request Outage Handling (`captured_gen == state_generation`):** When a worker is `HEALTHY` (`state_generation = g`) and a request hits a qualifying Redis availability error (`ConnectionError`, `TimeoutError`, `BusyLoadingError`):
  - The request **must never** bypass rate limiting.
  - Under short Lock #2, if `state == HEALTHY and state_generation == g`, the worker transitions `state -> UNAVAILABLE`, increments `state_generation` (`g + 1`), sets `next_probe_at = time.monotonic() + probe_interval_seconds`, and executes the In-Process check & reservation for **that same request** (`<= 1` local entry recorded; never double-recorded):
    - If In-Process permits -> allow (`200`/`201`).
    - If In-Process limit is reached -> return `429` with `Retry-After`.
    - If In-Process fails internally or hits `MAX_IN_PROCESS_KEYS` -> fail closed (`503 SERVICE_UNAVAILABLE`).
- **Scenario 1 — `HEALTHY` Concurrent Race (`A` Fails, `B` Returns Stale Redis Success):**
  1. Requests `A` and `B` both enter Phase 1 (Lock #1), read `(state=HEALTHY, captured_gen=g)`, and release the lock before executing Redis Lua in Phase 2 (zero lock held during I/O).
  2. `A` encounters a Redis availability error first, acquires Lock #2, sees `captured_gen == state_generation == g`, transitions worker to `(state=UNAVAILABLE, state_generation=g+1)`, and runs its single In-Process check/reservation.
  3. `B` finishes Phase 2 *after* `A`'s Lock #2 commit with a **stale Redis Lua success** (`allow` or `429`) and acquires Lock #2 (`captured_gen (g) != state_generation (g + 1)`):
     - `B` **must NOT** mutate `state`, `state_generation`, `grace_until`, or `next_probe_at`, **must NOT** revert `UNAVAILABLE -> HEALTHY`, and **must NOT** start `RECOVERY_GRACE`.
     - Because Redis Lua already executed once (`B`'s `member` was already evaluated), `B` **never** re-executes Redis Lua; instead it evaluates the **current** state under Lock #2 per the Stale Redis Result Rules below (`429` rejects; `allow` enforces `UNAVAILABLE`'s single In-Process check so `B` neither revives `HEALTHY` nor bypasses the active limiter).
- **Scenario 2 — Stale Outcome Re-Evaluation Rules (`captured_gen != state_generation`, Bounded Retry Cap `MAX_GENERATION_RETRIES = 2`):**
  Every request tracks `(member = uuid4().hex, local_reservation_id: str | None)` so it never records more than once in Redis `ZSET` or more than once in local `deque`. Whenever Lock #2 detects `captured_gen != state_generation`, **no stale result mutates `state`, `state_generation`, `grace_until`, or `next_probe_at`**, and fallback is **never** applied based on the old state; instead the request re-evaluates `(current_state, current_gen)` under `threading.Lock`:
  1. **On Stale Redis `429`:** Reject immediately with `429` (`Retry-After`); if this request held a tentative `local_reservation_id`, roll it back under Lock #2. Never retry Redis Lua; never mutate state.
  2. **On Stale Redis `allow`:** Redis Lua already evaluated and recorded `member` once (never re-call Redis Lua):
     - If `current_state == HEALTHY`: return `allow` (and roll back any tentative `local_reservation_id` if held from an earlier `RECOVERY_GRACE` step).
     - If `current_state == RECOVERY_GRACE`: ensure In-Process also permits (`reuse` existing `local_reservation_id` if already held, else check/reserve **one** local entry under Lock #2) -> allow only if both permit; return `429` (or `503` on key cap) if In-Process rejects.
     - If `current_state == UNAVAILABLE`: enforce **one** In-Process check/reservation (`reuse` if already held, else check/reserve once) while leaving `state = UNAVAILABLE` and `state_generation` untouched (only Probe Leader's `PING` may enter `RECOVERY_GRACE`).
  3. **On Stale Redis Availability Error (`ConnectionError`, `TimeoutError`, `BusyLoadingError`):**
     - **If `current_state == UNAVAILABLE`:** Do **not** call Redis Lua. Apply In-Process limiter **once** (`reuse` existing `local_reservation_id` if already reserved, otherwise perform **one** local check & reservation -> `allow` / `429` / fail-closed `503`). Zero double-recording.
     - **If `current_state == HEALTHY`:**
       - Roll back any tentative `local_reservation_id` (since `HEALTHY` uses Redis only).
       - If `retries >= MAX_GENERATION_RETRIES`: **fail closed `503 SERVICE_UNAVAILABLE`** (never allow without Redis or when prior Timeout outcome remains unverified).
       - Otherwise (`retries < MAX_GENERATION_RETRIES`), capture `(HEALTHY, current_gen)`, increment `retries += 1`, release `threading.Lock`, and **re-execute Section `3`'s atomic `ZSCORE` + `ZADD NX` Lua script once** using the **same per-request `member`**:
         - If Attempt 1 timed out *after* Redis admitted `member` and `member` is still active: Lua's `ZSCORE` check returns `{1, ...}` idempotently without modifying `ZCARD` or `existing_score`.
         - If Attempt 1 never recorded `member` (or `member` expired across windows): Lua re-evaluates `count < limit` atomically (`ZADD NX` on allow; `429` if window is now full) so retries never exceed `limit`.
       - Under Lock #2 on return:
         - If Lua succeeds with `state_generation == current_gen` -> return `allow` or `429`.
         - If Lua succeeds with `state_generation != current_gen` -> apply Stale Redis `allow`/`429` rule above without re-calling Redis.
         - If the retry fails with a qualifying Redis availability error (unknown outcome again due to `TimeoutError`/`ConnectionError`) -> re-evaluate `(state, state_generation)` under Lock #2: if `(HEALTHY, current_gen)` still matches, transition `HEALTHY -> UNAVAILABLE` (`state_generation += 1`) and apply In-Process once; if `current_state == UNAVAILABLE`, apply In-Process once; otherwise continue re-evaluating only if `retries < MAX_GENERATION_RETRIES`, else **fail closed `503 SERVICE_UNAVAILABLE`** (never allow optimistically on unconfirmed Timeout).
     - **If `current_state == RECOVERY_GRACE`:**
       - Never allow based on In-Process alone; must obey **both** In-Process and Redis Lua for `current_gen`.
       - Under Lock #2: ensure **one** local `local_reservation_id` (`reuse` existing if held, else check/reserve **one**; if In-Process rejects -> return `429` immediately without calling Redis; if `MAX_IN_PROCESS_KEYS` full -> fail closed `503`).
       - If `retries >= MAX_GENERATION_RETRIES`: roll back `local_reservation_id` and **fail closed `503 SERVICE_UNAVAILABLE`**.
       - Otherwise, capture `(RECOVERY_GRACE, current_gen, grace_elapsed)`, increment `retries += 1`, release `threading.Lock`, and **re-execute Section `3`'s `ZSCORE` + `ZADD NX` Lua script once** using the **same per-request `member`** (preserving any already-recorded Redis score and avoiding double local reservation). Under Lock #2 on return, evaluate under `current_gen` (rolling back `local_reservation_id` on `429` or `503`, keeping single `local_reservation_id` on `UNAVAILABLE` transition, or continuing bounded re-evaluation if `current_gen` moved again).

### 7.3 Independent Single-Flight Redis Health Probe During `UNAVAILABLE`
- **No Time-Only Recovery:** Workers **never** transition out of `UNAVAILABLE` merely because time elapsed; transition to `RECOVERY_GRACE` occurs **only** after an independent Redis Health Probe succeeds.
- **Independent of User Request Decision & Quota:** The Health Probe executes a safe read-only `PING` (`client.ping() is True`) — **never** the rate-limiter Lua script. It **never** adds dummy/synthetic entries to any `ZSET`, **never** consumes user quota, and **never** uses a Redis `429` response as a recovery signal. User requests during `UNAVAILABLE` remain governed solely by the In-Process limiter.
- **Configurable Interval & Explicit Bounded Timeout:**
  - `probe_interval_seconds`: configurable, default **`5.0` seconds** (`time.monotonic()`).
  - `probe_timeout_seconds`: explicit timeout **not exceeding** the application's configured Redis timeout (note: `backend/app/core/redis.py` currently sets `socket_connect_timeout=2` without `socket_timeout`; Step 2.2.2 must enforce an explicit `socket_timeout` alongside `socket_connect_timeout`, e.g., `<= 2.0s`, on the limiter/probe client so a stalled read cannot hang the Probe Leader).
- **Single-Flight & Guaranteed Cleanup (`try ... finally`):**
  1. Under short Lock #1 while `state == UNAVAILABLE`: the user request first performs its own In-Process check & local reservation (governing that user request). Independently, if `not probe_in_flight and time.monotonic() >= next_probe_at`, this request is elected **Probe Leader** (`probe_in_flight = True`, `next_probe_at = now_mono + probe_interval_seconds`, capturing `probe_gen = state_generation`). All other concurrent requests skip probing and execute In-Process only.
  2. Outside the lock (Phase 2), inside `try ... finally`, Probe Leader runs the bounded `PING` probe:
     - **Success (`PING` returns `True`):** under Lock #2, **only** if `state == UNAVAILABLE and state_generation == probe_gen`, transition `state -> RECOVERY_GRACE`, `state_generation += 1`, `grace_until = time.monotonic() + 60.0`. If `state_generation != probe_gen` (stale `PING`), do **not** mutate `state`, `state_generation`, or `grace_until`. (Probe Leader's own request was already decided in `UNAVAILABLE` by In-Process; subsequent requests linearized after Lock #2 enter `RECOVERY_GRACE`.)
     - **Redis availability failure (`ConnectionError`, `TimeoutError`, `BusyLoadingError`) or probe timeout:** under Lock #2, if `state == UNAVAILABLE and state_generation == probe_gen`, keep `state = UNAVAILABLE` and set `next_probe_at = time.monotonic() + probe_interval_seconds`.
     - **Unexpected internal exception:** **never** treated as a normal Redis outage or recovery; log safely with zero secrets/keys, keep `state = UNAVAILABLE` (if `probe_gen == state_generation`), and advance `next_probe_at` (while on `HEALTHY` / `RECOVERY_GRACE` paths, unexpected internal exceptions fail closed `503`/`500` without activating fallback).
     - **`finally` guarantee:** Under Lock #2, `probe_in_flight = False` is **always** restored on every outcome (success, connection failure, timeout, or unexpected exception) so the worker can never get stuck with `probe_in_flight = True`.

### 7.4 Lock-Safe Concurrency, Grace Exit Verification & Linearization Point (Per-Worker Only)
- **Short-Lived `threading.Lock`:** Protects `state`, `state_generation`, `grace_until`, `next_probe_at`, `probe_in_flight`, and local `deque` in memory only. **Never** held during Redis/RPC I/O. (Per-worker guarantee only; no distributed lock across workers.)
- **Linearization Point Definition:** A request's effective state and epoch `(captured_state, captured_gen)` are linearized at **Phase 1 (Lock #1)** when it atomically reads state and performs any required local reservation (any mismatch found in Lock #2 triggers Section `7.2` current-state re-evaluation — never an old-state decision):
  1. **Request A** acquires Lock #1 while `state == UNAVAILABLE` (not Probe Leader) -> linearized in `UNAVAILABLE`; governed solely by In-Process and never waits for Redis.
  2. **Request B** (Probe Leader in `UNAVAILABLE`) has its own request governed by In-Process from Lock #1, executes the independent bounded `PING` outside the lock, and if `PING` succeeds with `state_generation == probe_gen`, transitions `state -> RECOVERY_GRACE` (`state_generation += 1`) in Lock #2 (`probe_in_flight = False` guaranteed in `finally`).
  3. **Request C** acquires Lock #1 *after* Request B's Lock #2 commit -> linearized in `RECOVERY_GRACE`; reserves locally in Lock #1 (or returns `429` immediately without calling Redis if In-Process is full) and checks Redis Lua in Phase 2 (allowed only if both permit; rolls back `local_reservation_id` on Redis `429`).
- **Grace-Exit Verification Sequence (`time.monotonic() >= grace_until` while `state == RECOVERY_GRACE`):**
  1. **Phase 1 (Lock #1):** Worker does **not** transition on clock expiry alone. The request reads `(state=RECOVERY_GRACE, captured_gen=g)`, notes `grace_elapsed = True`, performs its single In-Process check & `local_reservation_id` (returning `429` immediately without calling Redis if local limit rejects), and releases Lock #1.
  2. **Phase 2 (Outside Lock):** Request executes Redis Lua (with per-request `member`).
  3. **Phase 3 (Lock #2):**
     - **If Redis Lua succeeds (`allow` or `429`, without connection/internal error):**
       - If `state == RECOVERY_GRACE and state_generation == g and grace_elapsed`: transition `state -> HEALTHY` (`RECOVERED_STABLE`), increment `state_generation` (`g + 1`), and clear `grace_until = None`. On `allow`, keep the Redis entry (`local_reservation_id` may be rolled back or expired naturally once in `HEALTHY`; keeping `deque` clean via rollback is preferred); on Redis `429`, roll back `local_reservation_id` and return `429`.
       - If `captured_gen != state_generation`: apply Section `7.2` Stale Redis `allow`/`429` re-evaluation rules (never revert `UNAVAILABLE` back to `RECOVERED_STABLE`, never re-call Redis, roll back `local_reservation_id` on `429` or `HEALTHY`, keep single local check if `UNAVAILABLE` or `RECOVERY_GRACE`).
     - **If Redis fails with a qualifying availability error:**
       - If `state == RECOVERY_GRACE and state_generation == g`: transition `state -> UNAVAILABLE`, increment `state_generation` (`g + 1`), set `next_probe_at = time.monotonic() + probe_interval_seconds`, and **retain the single Phase 1 `local_reservation_id`** (zero double-recording).
       - If `captured_gen != state_generation`: apply Section `7.2` Stale Availability Error re-evaluation rules using the already-held `local_reservation_id` (if `current_state == UNAVAILABLE`, retain single `local_reservation_id` without double-recording; if `current_state == HEALTHY` or `RECOVERY_GRACE`, re-evaluate within `MAX_GENERATION_RETRIES`, rolling back `local_reservation_id` if entering `HEALTHY` or failing closed `503` on retry exhaustion).
     - **If Redis Lua raises non-availability `ResponseError` / internal bug:** Fail closed (`503`/`500`), roll back tentative `local_reservation_id`, and do **not** transition to `RECOVERED_STABLE` or `UNAVAILABLE`.
- **Concurrent `RECOVERY_GRACE` Requests When Redis Outage Returns:**
  - Suppose concurrent requests $R_1 \dots R_m$ are all linearized in `RECOVERY_GRACE` at `captured_gen = g` in Phase 1 (each holds **at most one** `local_reservation_id` in `deque`, and Lock #1 is already released) and launch their Phase 2 Redis Lua calls **before** the first outage is detected:
  - When $R_1$ encounters a qualifying Redis availability error, it enters Lock #2, transitions `(RECOVERY_GRACE, g) -> UNAVAILABLE (g + 1)` (updating `next_probe_at`), and **retains its single Phase 1 `local_reservation_id`** (zero double-recording; $R_1$ is governed by that single In-Process reservation — never bypassed).
  - Every other already-in-flight request $R_j$ that hits a Redis availability error enters Lock #2 and sees `captured_gen (g) != state_generation`:
    - If `current_state == UNAVAILABLE`: it leaves `(UNAVAILABLE, g + 1)` intact and **retains its single Phase 1 `local_reservation_id`** (zero double-recording, no second local reservation).
    - If the worker has already moved again (e.g., recovered to `RECOVERY_GRACE` or `HEALTHY`), it follows Section `7.2` bounded re-evaluation rather than deciding from old state `g`.
  - Any already-in-flight $R_j$ whose Redis Lua call returned a stale success (`allow`/`429`) follows Section `7.2` Stale Redis Result rules (`cannot` revert `UNAVAILABLE` back to `HEALTHY`/`RECOVERED_STABLE`).
  - Requests arriving after $R_1$'s Lock #2 commit are linearized directly in `UNAVAILABLE` and skip Redis Lua.
- **Explicit Edge Cases & Step 2.2.2 Acceptance Requirements:**
  1. *Staggered worker recovery:* Each worker independently manages its own outage/grace state.
  2. *Worker restart during Grace Period:* Local memory & grace timer are lost for that worker; Redis continues enforcing for new requests (`In-Process` alone gives no distributed guarantee across restarts or multi-instance deployments).
  3. *Repeated Redis flapping:* Each qualifying availability error during grace switches back to `UNAVAILABLE`, and next healthy `PING` recovery resets `grace_until = now + 60s` while retaining valid timestamps in `deque`.
  4. *Unresolved Implementation Condition for Step 2.2.2:* `backend/app/core/redis.py` (`get_redis_client()`) currently passes `socket_connect_timeout=2` without `socket_timeout`; Step 2.2.2 must add and test an explicit `socket_timeout` so both normal Lua calls and the independent `PING` probe fail deterministically within bounded time.
