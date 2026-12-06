# MySQL & MariaDB Migration Reference

Apply this reference when the reviewed scope uses **MySQL (5.7 / 8.0 / 8.4+)** or **MariaDB (10.x / 11.x+)**, including RDS/Aurora MySQL and PlanetScale/Vitess-backed MySQL.

---

## 1. Implicit DDL Commit & Non-Atomic Migrations

- **DDL is NOT transactional**: In MySQL and MariaDB, `CREATE`, `ALTER`, `DROP`, and `TRUNCATE` trigger an **implicit `COMMIT`** before and after each statement.
- **Mid-script partial failure**: A multi-statement migration cannot be rolled back atomically if statement #2 fails—statement #1 is already permanently committed. Keep one logical DDL operation per migration file where practical, and document exact idempotent/recovery steps for partial failure.

---

## 2. Online DDL Algorithms, Locks & Sharp Edges

- **Always specify `ALGORITHM` and `LOCK` explicitly** when using native `ALTER TABLE` on live tables (e.g., `ALGORITHM=INSTANT`, or `ALGORITHM=INPLACE, LOCK=NONE`) so MySQL fails fast instead of silently falling back to `ALGORITHM=COPY, LOCK=SHARED`.
- **MySQL 8.0 vs. MariaDB `ALGORITHM=INSTANT` limits**:
  - In MySQL 8.0.29+, instant `ADD/DROP COLUMN` is subject to a **64-row-version limit** per table (`INFORMATION_SCHEMA.INNODB_TABLES.TOTAL_ROW_VERSIONS`). Once `TOTAL_ROW_VERSIONS` reaches `64`, the next `INSTANT` DDL fails or forces a rebuild (`OPTIMIZE TABLE` / `INPLACE` rebuild resets it).
  - MariaDB (10.3+) has different `ALGORITHM=INSTANT` / `ALGORITHM=NOCOPY` capabilities (e.g., instant trailing `ADD COLUMN` without the 64-version metadata counter, while `DROP COLUMN` / mid-table column ops differ by version)—always verify against the exact engine/version matrix.
  - `INSTANT` is unsupported on tables with `ROW_FORMAT=COMPRESSED`, `FULLTEXT` indexes, or certain column-position/table configurations.
- **Metadata Lock (MDL) queue amplification**:
  - Even `ALGORITHM=INPLACE, LOCK=NONE` requires an exclusive **Metadata Lock (MDL)** briefly at the start and end of the operation.
  - A single long-running `SELECT` or uncommitted transaction blocks the MDL acquisition and stalls **every subsequent query** on that table. Always set `SET SESSION lock_wait_timeout = 2;` (or framework equivalent) with bounded retries.
- **Online alter log exhaustion**: During `INPLACE` rebuilds, concurrent DML is buffered in `innodb_online_alter_log_max_size` (default `128MB`); heavy write traffic can abort the DDL mid-way with `ERROR 1799 (HY000): Creating index ... required more than 'innodb_online_alter_log_max_size'`.
- **Silent `ALGORITHM=COPY` triggers (full table lock + copy)**:
  - Crossing the **1-byte to 2-byte `VARCHAR` length-prefix boundary (255 bytes)**! Under `utf8mb4` (4 bytes/char), widening `VARCHAR(63)` (252 bytes) to `VARCHAR(64)` (256 bytes) **cannot** use `INPLACE` and forces a blocking `ALGORITHM=COPY` rebuild.
  - Changing column `NULL -> NOT NULL` requires `STRICT_ALL_TABLES`/`STRICT_TRANS_TABLES` for `INPLACE` rebuild (still scans/rebuilds rows and hits MDL + online alter log); changing character set/collation, changing primary key, or dropping/reordering certain columns in older versions triggers `COPY`.

---

## 3. Online Schema-Change Tooling & Replication

- **External online DDL (`gh-ost` / `pt-online-schema-change`)**:
  - Use `gh-ost` (binlog-based) or `pt-osc` (trigger-based) for large tables requiring `COPY` rebuilds, column drops, type changes, or `NOT NULL` conversions.
  - **Caveats**: `pt-osc` fails if the table already has triggers; `gh-ost` requires `ROW`-format binlogs and has specific foreign-key constraints (`--skip-foreign-key-checks` hazards—verify FK integrity carefully).
- **Backfills & replication lag**:
  - Never paginate backfills with `OFFSET`—scan by primary key ranges (`id > ? AND id <= ?`).
  - Monitor `Seconds_Behind_Source` (or `Seconds_Behind_Master`) and binlog disk growth; throttle batch sleep when replica lag crosses budget.

---

## 4. Foreign Keys, Charsets & Collations

- **Foreign key indexing**: InnoDB automatically creates an index on child FK columns if none exists (unlike PostgreSQL), **but** dropping that index later is blocked until the FK is dropped, and parent/child columns must match **exact** data type, signedness, charset, and collation.
- **`utf8` vs `utf8mb4` traps**: Legacy `utf8` (`utf8mb3`) truncates 4-byte Unicode (emojis/CJK) and cannot be joined/FK-linked efficiently with `utf8mb4` columns without index-crippling implicit conversions. Check `innodb_large_prefix` / `767`-byte vs `3072`-byte index prefix limits on older MySQL/MariaDB.

---

## 5. False-Safety Traps & Verification Tools

- **Traps**: Assuming `ALGORITHM=INPLACE` means zero locking (it still hits MDL at start/end); assuming `VARCHAR(60) -> VARCHAR(100)` is always `INPLACE` under `utf8mb4`; assuming a failed migration rolled back cleanly after an implicit DDL commit.
- **Inspection & linters**: `SHOW PROCESSLIST`, `performance_schema.metadata_locks`, `INFORMATION_SCHEMA.INNODB_TABLES` (`TOTAL_ROW_VERSIONS`), `SHOW REPLICA STATUS`, `gh-ost`, `pt-online-schema-change`, `skeema`, `atlas migrate lint`.
