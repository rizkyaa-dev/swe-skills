# PostgreSQL Migration Reference

Apply this reference when the reviewed scope uses **PostgreSQL (PG 11–17+)**, including managed Postgres (RDS, Cloud SQL, Supabase, Neon, AlloyDB).

---

## 1. Lock Queues, Timeouts & Transaction Semantics

- **Lock queue amplification (the silent outage)**: `ALTER TABLE` acquires `ACCESS EXCLUSIVE`—even if the metadata update takes `1 ms`, it **blocks behind** any long-running `SELECT`/autovacuum and **queues every subsequent `SELECT`/`INSERT`/`UPDATE`/`DELETE`** behind it until connection pools exhaust.
- **Mandatory timeout + retry guard**: Wrap lock-sensitive DDL in `SET LOCAL lock_timeout = '2s';` (and `SET LOCAL statement_timeout = '30s';` where appropriate) with an application/runner retry loop and jittered backoff on lock timeout (`55P03`).
- **Transactional DDL**: PostgreSQL DDL is transactional (`BEGIN ... COMMIT`), **except** `CREATE INDEX CONCURRENTLY`, `DROP INDEX CONCURRENTLY`, `REINDEX CONCURRENTLY`, `VACUUM`, and `ALTER TYPE ... ADD VALUE` (in older PG versions / outside-transaction rules).

---

## 2. High-Risk DDL Patterns & Safe Alternatives

- **Non-blocking index creation & `INVALID` cleanup**:
  - Use `CREATE INDEX CONCURRENTLY` and `DROP INDEX CONCURRENTLY` (must run outside a transaction block).
  - **Partitioned tables**: `CREATE INDEX CONCURRENTLY` cannot run directly on a partitioned parent table. Create `ON ONLY parent` (invalid), create `CONCURRENTLY` on each partition, then `ALTER INDEX ... ATTACH PARTITION` (index becomes valid once all partitions are attached).
  - **Partial-failure hazard**: If `CREATE INDEX CONCURRENTLY` fails mid-build (e.g., duplicate key on `UNIQUE` or deadlock), it leaves an `INVALID` index (`pg_index.indisvalid = false`) that still slows writes. Cleanup requires `DROP INDEX CONCURRENTLY IF EXISTS ...` before retrying.
- **Staged `NOT NULL` without full-table `ACCESS EXCLUSIVE` scan**:
  1. `ALTER TABLE t ADD CONSTRAINT t_col_nn CHECK (col IS NOT NULL) NOT VALID;` (takes `SHARE ROW EXCLUSIVE` briefly—blocks writes, allows reads; always pair with `lock_timeout`).
  2. `ALTER TABLE t VALIDATE CONSTRAINT t_col_nn;` (`SHARE UPDATE EXCLUSIVE`—allows concurrent reads and writes).
  3. On PG 12+, `ALTER TABLE t ALTER COLUMN col SET NOT NULL;` takes a brief `ACCESS EXCLUSIVE` lock and skips the full scan while a valid `CHECK (col IS NOT NULL)` exists; optionally drop the redundant check constraint afterward. (PG 18+ also supports `NOT NULL ... NOT VALID` directly—verify target version.)
- **Zero-downtime `UNIQUE` constraint**: Run `CREATE UNIQUE INDEX CONCURRENTLY idx_... ON t (col);`, then attach it via `ALTER TABLE t ADD CONSTRAINT uq_... UNIQUE USING INDEX idx_...;` (skips the long index-build lock).
- **Staged Foreign Keys & manual child indexes**:
  - PostgreSQL **does NOT automatically index child foreign-key columns**. Always create the supporting index `CONCURRENTLY` first unless measured access/delete patterns prove otherwise.
  - Add FKs with `ALTER TABLE child ADD CONSTRAINT ... FOREIGN KEY (...) REFERENCES parent (...) NOT VALID;`, then `VALIDATE CONSTRAINT ...;` (`SHARE UPDATE EXCLUSIVE` on child, `ROW SHARE` on parent). Note: `ADD CONSTRAINT ... FOREIGN KEY` takes `SHARE ROW EXCLUSIVE` on both tables briefly.
- **`ADD COLUMN ... DEFAULT` rewrite rules**:
  - PG 11+: `ADD COLUMN c type DEFAULT <non-volatile_expr>` (including `STABLE` expressions like `now()` / `CURRENT_TIMESTAMP`, evaluated once at `ALTER` time) is a fast metadata-only operation (`pg_attribute.atthasdef`/`attmissingval`).
  - **Volatile defaults** (`random()`, `clock_timestamp()`, `gen_random_uuid()`, `nextval()`) rewrite the entire table under `ACCESS EXCLUSIVE`. Add nullable first, set `DEFAULT`, and backfill in batches instead.
- **`ALTER COLUMN TYPE` rewrites**:
  - Most type changes (`INT -> BIGINT`, `NUMERIC(10,2) -> NUMERIC(12,2)`, `TIMESTAMP -> TIMESTAMPTZ`) trigger a full table + index rewrite under `ACCESS EXCLUSIVE`. Use Expand/Contract (add new column -> dual-write -> batched backfill -> swap) on large live tables.
  - Binary-coercible widening (`VARCHAR(50) -> VARCHAR(100)` or `VARCHAR -> TEXT`) is metadata-only in PG, **unless** referenced by a dependent view, index expression, or incompatible constraint.
- **Enums (`ALTER TYPE ... ADD VALUE`)**: Cannot be removed easily via `ALTER TYPE`; renaming/removing values requires creating a new type or switching to a lookup table/`CHECK` constraint.
- **Dependent objects & `CASCADE` trap**: Never use `DROP ... CASCADE` blindly—it silently destroys dependent views, materialized views, triggers, RLS policies, and foreign keys.

---

## 3. Backfill, WAL & Autovacuum Hazards

- **Table bloat & HOT updates**: Updating every row in a large table creates dead tuples and doubles table/index size if autovacuum cannot keep up. Batch by primary key (`WHERE id > $cursor AND id <= $cursor + $batch`), sleep/throttle on replication lag, and run `VACUUM` between large waves if needed.
- **WAL & replication lag**: Massive single-transaction `UPDATE`/`DELETE` spikes WAL generation, stalls streaming replicas, and can break logical replication / CDC slots.

---

## 4. False-Safety Traps

- Assuming `ADD COLUMN ... DEFAULT` is always instant without checking expression volatility.
- Assuming a metadata-only `ALTER TABLE` cannot cause an outage (it still queues behind long queries without `lock_timeout`).
- Leaving an `INVALID` concurrent index in place after a failed migration run.

---

## 5. Inspection & Verification Tools

- **Lock & activity inspection**: `pg_locks`, `pg_stat_activity`, `pg_index` (`indisvalid`, `indisready`), `pg_stat_replication` / `pg_replication_slots`.
- **Linters & planners**: `EXPLAIN` (verify index/plan assumptions), `squawk` (Postgres migration SQL linter), `strong_migrations` (Rails), `atlas migrate lint`. For `pgvector` (`HNSW` / `IVFFlat`) index migrations, also read [search-cache-graph-vector-and-baas.md](search-cache-graph-vector-and-baas.md).
