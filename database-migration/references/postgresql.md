# PostgreSQL & CockroachDB Migration Reference

Apply this reference when the reviewed scope uses **PostgreSQL (PG 11–18+)**—including managed Postgres (RDS, Aurora, Cloud SQL, Supabase, Neon, AlloyDB) and `pgvector`—or **CockroachDB**.

---

## 1. Connection Poolers, Timeouts & Transaction Semantics

- **PgBouncer / Supavisor vs. RDS Proxy**:
  - **PgBouncer / Supavisor** in transaction-pooling mode breaks session-level advisory locks (`Prisma`, `Rails`, `Flyway`, `golang-migrate`) and leaks/resets session `SET` timeouts (note: `SET LOCAL` inside an explicit transaction still works on PgBouncer, but runner advisory locks fail). Always run migrations via a **direct non-pooled endpoint (`directUrl`)**.
  - **RDS Proxy** uses **session pinning** when session state/advisory locks are used (degrading multiplexing rather than breaking locks), though a direct endpoint is still preferred for predictable DDL timeouts.
- **`SET LOCAL` vs. `CONCURRENTLY` timeout trap (critical)**:
  - `SET LOCAL lock_timeout = '2s';` works **only** inside an explicit `BEGIN ... COMMIT` transaction block. On autocommit statements (`CREATE INDEX CONCURRENTLY`), `SET LOCAL` is a **silent no-op** (warning only).
  - **NEVER set a short `lock_timeout` (like `'2s'`) on `CREATE/DROP INDEX CONCURRENTLY`**: `CONCURRENTLY` takes `SHARE UPDATE EXCLUSIVE` (does not block DML), but `lock_timeout` applies to `VirtualXactLock` waits—any query running >2s in the DB aborts the build and leaves an **`INVALID` index**. Instead, use `SET statement_timeout = 0;` (or configure via `directUrl` URI `?options=-c%20statement_timeout%3D0` / `ALTER ROLE <migrator>` for single-statement runners like Prisma).
  - For transactional `ALTER TABLE`, use `SET LOCAL lock_timeout = '2s';` with a **capped retry loop (3–5 attempts) + jittered backoff** on `55P03` (uncapped retries cause lock-queue sawtooths).
- **Lock modes vary by DDL**: Not all `ALTER TABLE` statements take `ACCESS EXCLUSIVE` (`VALIDATE CONSTRAINT` = `SHARE UPDATE EXCLUSIVE`; `ADD FOREIGN KEY ... NOT VALID` = `SHARE ROW EXCLUSIVE` on child + parent).

---

## 2. High-Risk DDL Patterns & Safe Alternatives

- **Non-blocking index creation, DB-wide waits & `INVALID` cleanup**:
  - `CREATE/DROP INDEX CONCURRENTLY` runs outside transactions and waits for active transactions in the **current database** (PG 14+ ignores other DBs in the cluster), including `pg_prepared_xacts`. Note: `hot_standby_feedback` holds back `xmin`/vacuum (causing bloat), not `VirtualXactLock`.
  - **Partitioned tables**: Create `ON ONLY parent` (invalid), create `CONCURRENTLY` on each partition, then `ALTER INDEX ... ATTACH PARTITION`.
  - **Cleanup**: Failed concurrent builds leave an `INVALID` index (`pg_index.indisvalid = false`) that still slows writes—clean up with `DROP INDEX CONCURRENTLY IF EXISTS ...` before retrying.
- **Staged `NOT NULL` (exact lock modes)**:
  1. `ALTER TABLE t ADD CONSTRAINT t_col_nn CHECK (col IS NOT NULL) NOT VALID;` — takes **`ACCESS EXCLUSIVE` briefly** (blocks reads & writes, skips table scan; requires `SET LOCAL lock_timeout` + retry).
  2. `ALTER TABLE t VALIDATE CONSTRAINT t_col_nn;` — takes `SHARE UPDATE EXCLUSIVE` (allows concurrent reads & writes).
  3. PG 12+: `ALTER TABLE t ALTER COLUMN col SET NOT NULL;` takes brief `ACCESS EXCLUSIVE` without full scan while a valid `CHECK (col IS NOT NULL)` exists. *(PG 18+ supports `NOT NULL ... NOT VALID` directly.)*
- **Zero-downtime `UNIQUE` / `PRIMARY KEY`**: `CREATE UNIQUE INDEX CONCURRENTLY idx_... ON t (col);` → `ALTER TABLE t ADD CONSTRAINT uq_... UNIQUE USING INDEX idx_...;` (takes brief `ACCESS EXCLUSIVE`—use `lock_timeout`). Note: `PRIMARY KEY USING INDEX` triggers a full-scan `SET NOT NULL` under `ACCESS EXCLUSIVE` unless key columns are already `NOT NULL`.
- **Foreign keys & manual child indexes**: PG **does NOT auto-index child FKs**. Create the child index `CONCURRENTLY` first, then `ADD CONSTRAINT ... FOREIGN KEY (...) REFERENCES parent (...) NOT VALID;` (`SHARE ROW EXCLUSIVE` on child + parent) followed by `VALIDATE CONSTRAINT`.
- **`ADD COLUMN ... DEFAULT` & `ALTER COLUMN TYPE`**:
  - PG 11+: Non-volatile & `STABLE` defaults (`now()`, `CURRENT_TIMESTAMP`) are metadata-only (`pg_attribute.atthasmissing` / `attmissingval`). **Volatile defaults** (`random()`, `clock_timestamp()`, `gen_random_uuid()`, `nextval()`) rewrite the table under `ACCESS EXCLUSIVE`—add nullable, set `DEFAULT`, and batch-backfill instead.
  - `VARCHAR` widening/`TEXT` and same-scale `NUMERIC(10,2)->NUMERIC(12,2)` avoid rewrites. PG 12+ `TIMESTAMP->TIMESTAMPTZ` (without `USING`, `TimeZone='UTC'`) avoids heap rewrite **but still rebuilds every index on that column under `ACCESS EXCLUSIVE`**. Altering columns referenced by **views** errors immediately.

---

## 3. Critical PG Traps, Backfills, `pgvector` & CockroachDB

- **Anti-wraparound autovacuum**: Autovacuum running `to prevent wraparound` **never yields** to `ALTER TABLE`, stalling DDL until wraparound completes.
- **`DROP COLUMN`, `REPLICA IDENTITY` & Enums**: `DROP COLUMN` hides the column (`attisdropped`) without reclaiming disk and still counts toward the **1,600-column-per-table limit**. Dropping/changing PK breaks logical replication/CDC (`REPLICA IDENTITY`). `ALTER TYPE ... ADD VALUE` (PG 12+) works in a transaction, but the new value cannot be used in the same transaction (`55P04`).
- **Keyset backfills**: Use `WHERE id > $cursor ORDER BY id LIMIT $batch` (or tuple cursor `(created_at, id)` for UUIDv4/composite PKs—never `OFFSET` or `id <= $cursor + $batch`).
- **`pgvector` (`HNSW` / `IVFFlat`)**: Never build `IVFFlat` on an empty table (produces corrupt centroids / zero recall—load representative data first). Build `HNSW` via `CREATE INDEX CONCURRENTLY` with adequate `maintenance_work_mem`. Model/dimension changes require a parallel `embedding_v2` column, async re-embed, and cutover.
- **CockroachDB**: Schema changes run as async jobs (`SHOW JOBS;`); never mix incompatible DDL + DML in one tx; 3 AM abort via `PAUSE JOB <id>;` / `CANCEL JOB <id>;`.

---

## 4. RBAC, Restore Markers & 3 AM Recovery

- **RBAC**: Verify `GRANT` on tables **and sequences** (`GRANT USAGE, SELECT ON ALL SEQUENCES`), plus `ALTER DEFAULT PRIVILEGES FOR ROLE <migrator>` (must match the exact migrating role, not just a superuser).
- **Restore markers**: Capture `SELECT pg_current_wal_lsn();` + cloud snapshot on **managed PG** (`pg_create_restore_point()` requires native superuser and fails with `permission denied` on RDS/Aurora/Cloud SQL/Supabase/Neon).
- **3 AM abort**: Inspect `pg_blocking_pids(pid)` (separate blocker vs. victim) and warn of **rollback storm** on uncommitted DML before `pg_cancel_backend(pid)` / `pg_terminate_backend(pid)`. Tools: `pg_locks`, `pg_stat_activity`, `pg_index`, `pg_stat_replication`, `squawk`, `strong_migrations`, `atlas`.
