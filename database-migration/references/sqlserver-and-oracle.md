# SQL Server & Oracle Database Migration Reference

Apply this reference when the reviewed scope uses **Microsoft SQL Server (MSSQL / Azure SQL)** or **Oracle Database (19c / 21c / 23ai)**.

---

## 1. SQL Server (MSSQL / Azure SQL)

- **`Sch-M` lock queue amplification**: DDL acquires a Schema Modification (`Sch-M`) lock—even a brief metadata change blocks behind long-running queries (including `Sch-S` schema stability locks held by `NOLOCK` readers) and queues all subsequent reads and writes.
  - Always guard lock-sensitive DDL with `SET LOCK_TIMEOUT 2000;` (milliseconds) and a bounded retry loop, or use `WAIT_AT_LOW_PRIORITY (MAX_DURATION = 1 MINUTES, ABORT_AFTER_WAIT = SELF)` on supported online operations. **Never** use `ABORT_AFTER_WAIT = BLOCKERS` without explicit human approval.
- **Online & Resumable DDL edition limits**:
  - `WITH (ONLINE = ON, RESUMABLE = ON)` requires **Enterprise / Developer / Azure SQL**—it fails on Standard and Express editions. Verify target edition before relying on `ONLINE = ON`.
  - `ADD COLUMN ... NOT NULL DEFAULT <const>` is metadata-only in SQL Server 2012+ Enterprise (and 2016 SP1+ Standard/Express for non-LOB types), **whereas** LOB (`MAX`), sparse, or non-constant expressions can rewrite rows.
- **Staged constraints & untrusted FK trap**:
  - Staged constraint pattern: `ALTER TABLE t WITH NOCHECK ADD CONSTRAINT ck_... CHECK (...);` followed by `ALTER TABLE t WITH CHECK CHECK CONSTRAINT ck_...;` (validates existing rows without blocking concurrent writes on `NOCHECK`, then marks `is_not_trusted = 0`). Leaving `is_not_trusted = 1` prevents the query optimizer from trusting the constraint.
  - SQL Server **does NOT automatically index child foreign-key columns**—assess and create supporting nonclustered indexes (`WITH (ONLINE = ON)` where supported) first.
- **Lock escalation & T-log bloat**: Large `UPDATE`/`DELETE` batches (>~5,000 locks) escalate to a full table lock (`TABLOCK`) and bloat the transaction log. Batch by clustered key via `DELETE/UPDATE TOP (N)`, monitor `sys.dm_db_log_space_usage` and Availability Group redo lag.
- **Schema-bound dependencies**: Views or functions created `WITH SCHEMABINDING` block DDL on underlying columns—inspect `sys.sql_expression_dependencies` before altering columns.

---

## 2. Oracle Database (19c / 21c / 23ai)

- **Implicit DDL commit**: Every DDL statement issues an **implicit `COMMIT`** before and after execution. Multi-statement scripts are non-atomic—design one logical DDL change per step with explicit mid-flight recovery.
- **Lock safety (`DDL_LOCK_TIMEOUT`)**: By default, `DDL_LOCK_TIMEOUT = 0`, causing DDL to fail immediately with `ORA-00054: resource busy` under contention. Set a bounded `ALTER SESSION SET DDL_LOCK_TIMEOUT = 5;` with retry rather than unbounded waits.
- **Online DDL & `SET UNUSED`**:
  - Use `CREATE INDEX ... ONLINE` / `ALTER TABLE ... MOVE ONLINE` where supported (verify Enterprise Edition licensing/features).
  - `ADD COLUMN ... DEFAULT <const> NOT NULL` is metadata-only in modern Oracle (11g+/12c+ with nuances for LOB/encrypted columns); verify on target version.
  - Avoid `ALTER TABLE ... DROP COLUMN` on huge live tables—use `ALTER TABLE t SET UNUSED (col);` (fast metadata hide) followed by `ALTER TABLE t DROP UNUSED COLUMNS CHECKPOINT 10000;` during low traffic.
- **Unindexed child FK hazard**: Oracle **does NOT auto-index child FKs**, and an unindexed child FK causes a **full table lock on the child table** whenever a parent row is deleted or its PK is updated.
- **PL/SQL invalidation, EBR & UNDO**: DDL invalidates dependent packages/views/triggers (`DBA_OBJECTS WHERE STATUS = 'INVALID'`). For zero-downtime application cuts, evaluate Edition-Based Redefinition (EBR). Throttle backfills to avoid UNDO exhaustion (`ORA-01555: snapshot too old`) and archive-log bursts.

---

## 3. False-Safety Traps & Verification Tools

- **Traps**: Assuming `ONLINE = ON` works on SQL Server Standard; leaving constraints untrusted (`is_not_trusted = 1`); omitting child FK indexes in Oracle; assuming Oracle DDL rolls back on failure.
- **Tools**: `sys.dm_tran_locks`, `sys.dm_exec_requests`, `sys.foreign_keys`, `sys.dm_db_log_space_usage`, `SqlPackage`/DacFx (SQL Server); `V$LOCK`, `DBA_OBJECTS`, `DBA_CONSTRAINTS`, `Liquibase`/`Flyway` (Oracle).
