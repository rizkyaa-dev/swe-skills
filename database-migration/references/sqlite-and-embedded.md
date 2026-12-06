# SQLite & Embedded Database Migration Reference

Apply this reference when the reviewed scope uses **SQLite 3**, **LibSQL / Turso**, **SQLCipher**, **LiteFS**, or embedded mobile/desktop SQLite stores (Android Room, iOS GRDB/CoreData, Flutter `sqflite`/`drift`, Electron/Tauri local DBs).

---

## 1. `ALTER TABLE` Limits & the Official 12-Step Table Rebuild

- **Limited native `ALTER TABLE`**: SQLite supports `RENAME TABLE`, `RENAME COLUMN`, `ADD COLUMN` (no `PRIMARY KEY`, no `UNIQUE`, no `CHECK` referencing other columns, and **`DEFAULT CURRENT_TIMESTAMP` / `CURRENT_DATE` / `CURRENT_TIME` ALWAYS fails** even when nullable—only constant defaults are allowed), and `DROP COLUMN` (SQLite 3.35.0+, fails if referenced by indexes, triggers, views, `CHECK`, `UNIQUE`, or `FOREIGN KEY`).
- **Any other schema change** (`ALTER COLUMN TYPE`, adding/removing `NOT NULL`, changing `PRIMARY KEY`, modifying `CHECK`/`FOREIGN KEY` constraints) requires the **official 12-step table rebuild**:
  1. **Outside** any transaction, run `PRAGMA foreign_keys = OFF;` (toggling `foreign_keys` *inside* a transaction is silently ignored!).
  2. Start with **`BEGIN IMMEDIATE;`** (see Section 2—never `BEGIN TRANSACTION;` / `DEFERRED` in WAL mode).
  3. Record all existing indexes, triggers, and views referencing the table from `sqlite_schema` (`sqlite_master`); **drop any dependent views/triggers referencing altered/dropped columns BEFORE step 8** (otherwise `RENAME` fails!).
  4. `CREATE TABLE new_table (...);` with the updated schema.
  5. `INSERT INTO new_table (...) SELECT ... FROM old_table;`
  6. If the table uses `AUTOINCREMENT`, capture its current `sqlite_sequence` value (`SELECT seq FROM sqlite_sequence WHERE name = 'old_table';`).
  7. `DROP TABLE old_table;` (permanently deletes attached indexes, triggers, and its `sqlite_sequence` row).
  8. `ALTER TABLE new_table RENAME TO old_table;`
  9. Recreate **every** index and trigger captured in step 3; if step 6 applied, restore `sqlite_sequence` safely without creating duplicate rows (`sqlite_sequence` has no `UNIQUE` constraint on `name`!): `UPDATE sqlite_sequence SET seq = MAX(seq, <saved>) WHERE name = 'old_table';` followed by `INSERT INTO sqlite_sequence (name, seq) SELECT 'old_table', <saved> WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'old_table');`.
  10. Recreate and validate all dependent views referencing `old_table`.
  11. Run `PRAGMA foreign_key_check;` (and `PRAGMA integrity_check;` on critical rebuilds), then `COMMIT;`.
  12. `PRAGMA foreign_keys = ON;`
- **Silent object & sequence loss**: Always diff `sqlite_schema` before and after rebuild, and verify `sqlite_sequence` has a single accurate row.

---

## 2. WAL Locking (`BEGIN IMMEDIATE`), Disk Headroom & Safe Backups

- **`BEGIN IMMEDIATE` vs. `BEGIN DEFERRED` bug**: In WAL mode, a `DEFERRED` transaction (`BEGIN TRANSACTION;`) that reads `sqlite_schema` and then upgrades to a write **ignores `PRAGMA busy_timeout`** and immediately fails with `SQLITE_BUSY_SNAPSHOT`. Always set `PRAGMA busy_timeout = 5000;` and start migrations with **`BEGIN IMMEDIATE;`**.
- **2x disk headroom**: Rebuilding a large table duplicates its data before `DROP TABLE`—verify **>= 2x table size** free disk space to avoid `SQLITE_FULL` mid-migration.
- **WAL backups & LiteFS**: Never back up a live WAL-mode DB by copying only `.db` (uncheckpointed writes live in `-wal`/`-shm`). Use the SQLite Online Backup API, `VACUUM INTO 'backup.db'`, or `sqlite3 ... ".backup ..."`. On **LiteFS**, execute migrations only on the primary lease holder.

---

## 3. `STRICT` Tables, App Version Jumps & Inspection

- **`STRICT` tables (3.37+)**: Standard SQLite uses type affinity (an `INTEGER` column can hold `'abc'`). Profile dirty rows (`SELECT count(*) FROM t WHERE typeof(col) != 'integer'`) before migrating to `STRICT`.
- **On-device multi-version jumps**: Mobile/desktop users skip versions (`v1 -> v5`). Test both fresh installs and multi-step upgrade chains (`v1 -> v2 -> ... -> vN` and `v1 -> vN`), ensuring idempotency if the OS kills the app mid-upgrade.
- **Inspection**: `PRAGMA table_info(t);`, `PRAGMA foreign_key_check;`, `PRAGMA integrity_check;`, `SELECT type, name, sql FROM sqlite_schema ORDER BY type, name;`.
