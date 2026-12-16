# Operation — DB close vs DB connection-limit (reason discrimination)

**When to use:** a `db_*` service is confirmed as the faulty component (JDBC failures
localized to it) and you must choose the **reason**: `DB connection limit` vs `DB close`.

**Decisive signal = DB liveness, NOT the direction of the session count.** Do not use
`Sess_Connect` rising/falling as the discriminator — under a connection limit on this
dataset `Sess_Connect` can *drop* (capped/dropped sessions), so a drop does **not** imply
a shutdown.

**Pull these from `metric_service.csv` for the DB over the window:**
`On_Off_State`, `tnsping_result_time`, `Login_Per_Sec`, `Proc_User_Used_Pct`,
`Sess_Connect`, `TPS_Per_Sec`.

**Read it like this:**
- **DB connection limit** (DB *alive*, refusing new sessions):
  - liveness **intact** — `On_Off_State` stays up (=1), `tnsping_result_time` keeps responding;
  - `Login_Per_Sec` **spikes** (reconnect storm) and process activity continues;
  - JDBC failures are **fast rejections** (~tens of ms), not timeouts.
  - → a reconnect storm against a still-reachable DB *is* the connection-limit signature.
- **DB close** (DB *down*): requires **positive liveness-down evidence** —
  `On_Off_State` flips to **0** / `tnsping_result_time` stops responding (→0), and
  `Login_Per_Sec` + process activity go toward **zero** (nothing to reconnect to).
  Connection attempts TCP-refuse or time out rather than returning a DB-level
  "too many connections".

**Rule of thumb:** reconnect storm + liveness intact + fast reject ⇒ **connection limit**.
Reserve **db close** for demonstrated unreachability (`On_Off_State`→0 / `tnsping`→0).

**Output:** the reason + the liveness evidence (`On_Off_State` / `tnsping_result_time`)
that decided it.
