# Operation — Trace caller-pivot (cause DB vs victim DB)

**When to use:** a `db_*` shows elevated JDBC latency or failures and you must decide
whether the DB is the **root cause** or a **victim** of a specific caller.

**Idea:** if a DB is genuinely faulty it is slow/failing for **every** caller; if it is a
victim, it is slow **only when called by the one saturated container**.

**Procedure / query shape:**
1. `trace_span.csv`, filter `callType == 'JDBC'` over the window.
2. Pivot `elapsedTime` (and failure rate from `success`) by **calling `cmdb_id`
   (container) × `dsName` (DB)**.
3. Read the pattern:
   - DB slow/failing across **all** callers ⟹ the DB is the cause.
   - DB slow/failing **only** from one container, normal from the others ⟹ that DB is a
     **victim**; the cause is the saturated caller (confirm with its container metrics).

**Output:** direction verdict (cause vs victim) + the caller×DB latency table as evidence.
