# MySQL, MariaDB, TiDB & Vitess Migration Reference

Apply this reference when the reviewed scope uses **MySQL (5.7 / 8.0 / 8.4+)**, **MariaDB (10.x / 11.x+)**, **TiDB**, or **Vitess**.

---

## 1. Implicit DDL Commit & Non-Atomic Migrations

- **DDL is NOT transactional**: `CREATE`, `ALTER`, `DROP`, and `TRUNCATE` trigger an **implicit `COMMIT`** before and after each statement (**except** `CREATE TEMPORARY TABLE` / `DROP TEMPORARY TABLE`).
- **Mid-script partial failure**: If statement #2 fails, statement #1 is already permanently committed. Keep one logical DDL operation per migration file where practical, and document exact recovery steps for partial failure.

---

## 2. Online DDL Algorithms, Version Bugs & Sharp Edges

- **Direct connection & timeouts**: Bypass ProxySQL multiplexing/pooling; set `SET SESSION lock_wait_timeout = 2;` with capped retries (3–5 attempts + jitter to avoid lock-queue sawtooths).
- **Specify `ALGORITHM` and `LOCK` explicitly** on live tables (e.g., `ALGORITHM=INSTANT`, or `ALGORITHM=INPLACE, LOCK=NONE`) so MySQL fails fast instead of silently falling back to `ALGORITHM=COPY, LOCK=SHARED`.
- **MySQL 8.0 vs. MariaDB `ALGORITHM=INSTANT` limits & bugs**:
  - **MySQL 8.0.29–8.0.31 corruption/crash hazard**: `INSTANT DROP COLUMN` and mid-table `INSTANT ADD COLUMN` have documented corruption/crash bugs in MySQL **8.0.29–8.0.31**—require **>= 8.0.32** or avoid `INSTANT` drops/mid-table adds on affected versions.
  - **64-row-version cap (MySQL 8.0.29+)**: `INFORMATION_SCHEMA.INNODB_TABLES.TOTAL_ROW_VERSIONS` caps at `64`; the 65th `INSTANT` DDL fails or forces a rebuild (`OPTIMIZE TABLE` / `INPLACE` resets it). `INSTANT DROP COLUMN` also does **not** reclaim disk space immediately.
  - **MariaDB (10.3+)**: Supports `ALGORITHM=INSTANT` (trailing `ADD COLUMN` without the 64-version cap) and `ALGORITHM=NOCOPY`; verify exact capabilities against the target MariaDB version.
- **Metadata Lock (MDL) & online alter log**:
  - Even `ALGORITHM=INPLACE, LOCK=NONE` requires an exclusive **MDL** briefly at start and end—any long `SELECT` or uncommitted transaction stalls all subsequent queries.
  - Heavy concurrent writes during `INPLACE` can overflow `innodb_online_alter_log_max_size` (`128MB` default) and abort with `ERROR 1799`.
- **Silent `ALGORITHM=COPY` triggers**:
  - Crossing the **1-byte to 2-byte `VARCHAR` length-prefix boundary (255 bytes)**: under `utf8mb4` (4 bytes/char), widening `VARCHAR(63)` (252 bytes) to `VARCHAR(64)` (256 bytes) forces a blocking `ALGORITHM=COPY` rebuild.
  - `NULL -> NOT NULL` requires `STRICT_ALL_TABLES` / `STRICT_TRANS_TABLES` for `INPLACE` rebuild (still scans/rebuilds rows). Changing charset/collation or standalone `DROP PRIMARY KEY` forces `COPY` (note: `DROP PRIMARY KEY, ADD PRIMARY KEY` combined is `INPLACE` in MySQL 8.0).

---

## 3. `gh-ost` / `pt-osc` Circuit-Breakers & Keyset Backfills

- **External online DDL (`gh-ost` / `pt-online-schema-change`)**:
  - Use for large live tables requiring `COPY` rebuilds, type changes, or `NOT NULL` conversions. `pt-osc` fails if the table already has triggers; `gh-ost` requires `ROW`-format binlogs.
  - **Critical `gh-ost` FK flag trap**: `--skip-foreign-key-checks` only skips the startup safety check and **still fails** if FKs exist—the flag that drops FKs on the cutover table is **`--discard-foreign-keys`** (destructive to FK enforcement—require explicit approval!).
  - **Mandatory SRE circuit-breakers**: Configure `--max-load` (e.g. `Threads_running=25`), `--critical-load`, `--max-lag-millis`, `--postpone-cut-over-flag-file`, and `--panic-flag-file` (or `pt-osc` `--max-load` / `--critical-load`).
- **Keyset batching**: Backfill via `WHERE id > ? ORDER BY id LIMIT ?` (or tuple cursor `(created_at, id)` for UUIDs—never `OFFSET` or `id <= cursor + batch`), throttling on `Seconds_Behind_Source` and binlog headroom.
- **TiDB & Vitess**: TiDB runs async DDL (`ADMIN SHOW DDL JOBS;` / `ADMIN CANCEL DDL JOBS <id>;`); Vitess requires `VSchema` updates + Online DDL (`--ddl_strategy=vitess`/`gh-ost`).

---

## 4. Foreign Keys, Charsets, RBAC & 3 AM Recovery

- **Foreign keys & charsets**: InnoDB auto-indexes child FK columns, but parent/child columns must match exact type, signedness, charset, and collation. Legacy `utf8` (`utf8mb3`) truncates 4-byte Unicode and breaks index usage when joined to `utf8mb4`.
- **RBAC & pre-deploy markers**: Verify runtime `GRANT`s on new tables. Capture **`SHOW BINARY LOG STATUS;`** (MySQL **8.4+**, where `SHOW MASTER STATUS` was removed!) or `SHOW MASTER STATUS;` (`<=8.0`/MariaDB) + `SELECT @@GLOBAL.gtid_executed;`.
- **3 AM abort**: Inspect `SHOW PROCESSLIST` / `performance_schema.metadata_locks`; warn of InnoDB undo **rollback storm** on large uncommitted DML before running `KILL QUERY <id>`. Tools: `skeema`, `atlas migrate lint`.
