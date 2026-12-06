# SQLite & Embedded Database Migration Reference

Apply this reference when the reviewed scope uses **SQLite 3**, **LibSQL / Turso**, **SQLCipher**, or embedded mobile/desktop SQLite stores (Android Room, iOS GRDB/CoreData, Flutter `sqflite`/`drift`, Electron/Tauri local DBs).

---

## 1. `ALTER TABLE` Limits & the 12-Step Table Rebuild

- **Limited native `ALTER TABLE`**: SQLite supports `RENAME TABLE`, `RENAME COLUMN`, `ADD COLUMN` (with restrictions: no `PRIMARY KEY`, no `UNIQUE`, no `CHECK` referencing other columns, no non-constant `DEFAULT` like `CURRENT_TIMESTAMP` in some forms unless nullable), and `DROP COLUMN` (SQLite 3.35.0+, fails if referenced by indexes, triggers, views, `CHECK`, `UNIQUE`, or `FOREIGN KEY`).
- **Any other schema change** (`ALTER COLUMN TYPE`, adding/removing `NOT NULL`, changing `PRIMARY KEY`, modifying `CHECK`/`FOREIGN KEY` constraints) requires the **12-step table rebuild**:
  1. **Outside** any transaction, run `PRAGMA foreign_keys = OFF;` (toggling `foreign_keys` *inside* a transaction is silently a no-op in SQLite!).
  2. `BEGIN TRANSACTION;`
  3. Record all existing indexes, triggers, and views referencing the table (`sqlite_schema` / `sqlite_master`).
  4. `CREATE TABLE new_table (...);` with the updated schema.
  5. `INSERT INTO new_table (...) SELECT ... FROM old_table;`
  6. `DROP TABLE old_table;` (this **permanently deletes** all indexes and triggers attached to `old_table`!).
  7. `ALTER TABLE new_table RENAME TO old_table;`
  8. Recreate **every** index and trigger captured in step 3.
  9. Recreate or validate dependent views referencing the table.
  10. Run `PRAGMA foreign_key_check;` (and `PRAGMA integrity_check;` on critical rebuilds).
  11. `COMMIT;`
  12. `PRAGMA foreign_keys = ON;`
- **Silent object loss trap**: Dropping `old_table` without recreating its indexes, triggers, and views leaves the schema silently broken or unindexed. Always diff `sqlite_schema` (`sqlite_master`) before and after rebuild.

---

## 2. Concurrency, WAL & Backup Safety

- **Single-writer lock & `SQLITE_BUSY`**: SQLite allows only one writer at a time. Set `PRAGMA busy_timeout = 5000;` (or appropriate ms) before running migrations on shared local/server SQLite instances (e.g., LiteFS, single-node web apps) to avoid immediate `SQLITE_BUSY` failures.
- **WAL mode & live backups**: Never back up a live WAL-mode SQLite database by copying only the main `.db` file—uncheckpointed writes live in `-wal` and `-shm`. Use the SQLite Online Backup API, `VACUUM INTO 'backup.db'`, or `sqlite3 ... ".backup ..."`.

---

## 3. Type Affinity, `STRICT` Tables & Dirty Data

- **Dynamic typing trap**: Standard SQLite tables use type affinity, not strict enforcement—an `INTEGER` column can silently contain `'abc'` strings. Before migrating to `STRICT` tables (SQLite 3.37+) or adding `CHECK(typeof(col) = 'integer')`, profile existing rows (`SELECT count(*) FROM t WHERE typeof(col) != 'integer'`).

---

## 4. On-Device / Embedded App Upgrade Chains

- **Multi-version jump hazard**: Users on mobile or desktop apps frequently upgrade from `v1` directly to `v5`, skipping `v2`–`v4`.
- **Required verification**: Test both fresh installs and **multi-step upgrade paths** (`v1 -> v2 -> ... -> vN` and `v1 -> vN` where applicable), ensuring every migration step is transactional/idempotent against interrupted app launches (e.g., OS killing the app mid-upgrade).

---

## 5. Inspection & Verification Tools

- `PRAGMA table_info(table_name);`, `PRAGMA index_list(table_name);`, `PRAGMA foreign_key_list(table_name);`
- `PRAGMA foreign_key_check;`, `PRAGMA integrity_check;`
- `SELECT type, name, sql FROM sqlite_schema ORDER BY type, name;` (alias `sqlite_master`; diff before and after table rebuilds).
