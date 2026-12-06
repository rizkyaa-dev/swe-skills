# SQL Server & Oracle Database Migration Reference

Apply this reference when the reviewed scope uses **Microsoft SQL Server (MSSQL / Azure SQL)** or **Oracle Database (19c / 21c / 23ai)**.

---

## 1. SQL Server (MSSQL / Azure SQL)

- **`Sch-M` lock queue amplification**: DDL acquires a Schema Modification (`Sch-M`) lock—even a brief metadata change blocks behind long-running queries (including `Sch-S` schema stability locks held by `NOLOCK` readers) and queues all subsequent reads and writes.
  - Guard lock-sensitive DDL with `SET LOCK_TIMEOUT 2000;` (ms) + capped retry loop (and reset `SET LOCK_TIMEOUT -1;` afterward on pooled connections), or `WAIT_AT_LOW_PRIORITY (MAX_DURATION = 1 MINUTES, ABORT_AFTER_WAIT = SELF)` on supported online operations. **Never** use `ABORT_AFTER_WAIT = BLOCKERS` without explicit human approval.
- **Edition & version limits (`ONLINE`, `RESUMABLE`, `DEFAULT`)**:
  - `WITH (ONLINE = ON)` requires **Enterprise / Developer / Azure SQL** (fails on Standard and Express).
  - `RESUMABLE = ON` support varies by version: `ALTER INDEX ... REBUILD` (2017+), `CREATE INDEX` (2019+), `ADD CONSTRAINT` PK/UQ (2022+).
  - **Metadata-only `ADD COLUMN ... NOT NULL DEFAULT <const>` is Enterprise / Developer / Azure SQL ONLY** (2012+ Enterprise; on **Standard / Express**, even 2016 SP1+, it performs a full size-of-data rewrite + T-log bloat!). LOB (`MAX`), sparse, and non-constant defaults also rewrite.
- **Staged constraints (`WITH NOCHECK` vs. `WITH CHECK` lock reality)**:
  - `ALTER TABLE t WITH NOCHECK ADD CONSTRAINT ck_... CHECK (...);` is a fast metadata-only lock (`is_not_trusted = 1`).
  - **Warning:** `ALTER TABLE t WITH CHECK CHECK CONSTRAINT ck_...;` holds **`Sch-M` for the ENTIRE table scan** (blocking all concurrent reads and writes—it is **NOT** online like PostgreSQL `VALIDATE CONSTRAINT`!). Schedule accordingly or leave untrusted only with documented optimizer impact.
  - SQL Server **does NOT automatically index child FK columns**—create supporting nonclustered indexes (`WITH (ONLINE = ON)` where supported) first.
- **Lock escalation & CTE batching**: Large DML batches (>~5,000 locks) escalate to a full table lock and bloat the T-log. T-SQL forbids `ORDER BY` directly on `UPDATE/DELETE TOP (N)`—use a **CTE** (`WITH batch AS (SELECT TOP (1000) id FROM t WHERE ... ORDER BY id) DELETE FROM batch;`) or clustered-key range loop, and monitor `sys.dm_db_log_space_usage` / Availability Group redo lag. Check `sys.sql_expression_dependencies` for `WITH SCHEMABINDING` views/functions.
- **RBAC & 3 AM**: Verify runtime `GRANT`s; warn of **rollback storm** on large uncommitted DML before `KILL <spid>`; inspect `sys.dm_tran_locks`, `sys.dm_exec_requests`, `sys.foreign_keys`, `SqlPackage`/DacFx.

---

## 2. Oracle Database (19c / 21c / 23ai)

- **Implicit DDL commit**: Every DDL statement issues an **implicit `COMMIT`** before and after execution—multi-statement scripts are non-atomic.
- **Lock safety (`DDL_LOCK_TIMEOUT`)**: Default `DDL_LOCK_TIMEOUT = 0` fails immediately (`ORA-00054`). Set bounded `ALTER SESSION SET DDL_LOCK_TIMEOUT = 5;` with capped retries (and reset on pooled sessions).
- **Online DDL, `DEFAULT` versions & `SET UNUSED`**:
  - Use `CREATE INDEX ... ONLINE` / `ALTER TABLE ... MOVE ONLINE` where supported (verify Enterprise Edition).
  - Metadata-only `DEFAULT` applies to `NOT NULL DEFAULT <const>` since **11g+** and nullable `DEFAULT <const>` since **12c+** (subject to LOB/encrypted caveats).
  - Avoid `DROP COLUMN` on huge live tables—use `ALTER TABLE t SET UNUSED (col);` followed by `ALTER TABLE t DROP UNUSED COLUMNS CHECKPOINT 10000;` during low traffic.
- **Unindexed child FK hazard**: Oracle **does NOT auto-index child FKs**. An unindexed child FK acquires a **TM Mode 4/5 table lock on the child table for the duration of the parent `DELETE` or PK `UPDATE` statement** (`enq: TM - contention` / deadlocks).
- **PL/SQL invalidation, EBR & 3 AM**: DDL invalidates dependent objects (`DBA_OBJECTS WHERE STATUS = 'INVALID'`). Use Edition-Based Redefinition (EBR) for zero-downtime cuts. Throttle backfills to avoid `ORA-01555` (UNDO exhaustion). Verify runtime `GRANT`s. Abort active SQL via **`ALTER SYSTEM CANCEL SQL 'sid, serial#'`** (18c+, `'sid, serial#, @inst_id'` on RAC); inspect `V$LOCK`, `DBA_CONSTRAINTS`.
