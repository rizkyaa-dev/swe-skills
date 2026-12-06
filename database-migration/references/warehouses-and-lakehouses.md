# Cloud Warehouses & Lakehouse Migration Reference

Apply this reference when the reviewed scope uses **Google BigQuery**, **Snowflake**, **Amazon Redshift**, **Delta Lake / Apache Iceberg / Databricks**, or **dbt**.

---

## 1. Analytical Consumer Blast-Radius

- **Downstream consumers**: Warehouse tables feed BI dashboards, downstream SQL views, ML feature pipelines, and reverse-ETL syncs. Silent changes to column names, types, nullability, or row grain break pipelines without immediate app errors.

---

## 2. Cloud Data Warehouses (`BigQuery`, `Snowflake`, `Amazon Redshift`)

- **BigQuery**:
  - Changing column types incompatibly, partitioning, or clustering requires creating a new table, backfilling, and swapping via an authorized view or atomic table replacement (verify IAM policies, labels, and KMS keys are preserved).
  - Enforce `--dry_run` byte estimates and `maximum_bytes_billed` guards on backfills to prevent runaway scan costs.
- **Snowflake**:
  - Use **Zero-Copy Cloning** (`CREATE TABLE ... CLONE ...` / `CREATE DATABASE ... CLONE ...`) for instant disposable migration testing and pre-change backups.
  - Verify `DATA_RETENTION_TIME_IN_DAYS` (Time Travel) before destructive DDL; when using `ALTER TABLE ... SWAP WITH ...`, explicitly verify grants, Streams, Tasks, and Dynamic Tables afterward.
- **Amazon Redshift**:
  - Altering `DISTKEY` or `SORTKEY` triggers background redistribution or requires a deep copy (verify free disk headroom and table locks).
  - Avoid `DROP ... CASCADE` blindly—it silently destroys dependent non-late-binding views. Run `VACUUM` and `ANALYZE` after large backfills.

---

## 3. Lakehouse Formats (`Delta Lake`, `Apache Iceberg`, `Databricks`)

- **Immutable Parquet / ORC files**:
  - Renaming or dropping columns requires format-level Column Mapping (`delta.columnMapping.mode = 'name'` or Iceberg field-ID evolution) or rewriting underlying data files—verify **all** reader engines (Spark, Trino, DuckDB, Snowflake, BigQuery) support the active table protocol version before upgrading `minReaderVersion`/`minWriterVersion`.
- **Time-travel retention hazard**: Never run `VACUUM ... RETAIN 0 HOURS` (requires disabling safety checks and destroys snapshot rollback while breaking concurrent readers).

---

## 4. Transformation Frameworks (`dbt`)

- **Full-refresh guard**: `dbt run --full-refresh` drops and rebuilds incremental tables. On large tables or irreplaceable historical/append-only sources (where raw events have expired), treat `--full-refresh` as a destructive Hard-Gate operation requiring explicit human approval (`R-DB-02`, `R-DB-03`).
- **Contracts & schema evolution**: Enforce `contract: { enforced: true }` on public/shared marts, set explicit `on_schema_change` (`fail` or `append_new_columns` rather than blind `sync_all_columns`), and check downstream impact via `dbt ls --select <model>+` on an isolated dev/clone schema before production.

---

## 5. False-Safety Traps & Verification

- **Traps**: Testing on a `LIMIT 100` sample hides warehouse scan costs, partition skew, and Spark OOM; assuming `SWAP WITH` preserves Snowflake Streams/grants automatically; running `VACUUM RETAIN 0` on Delta tables.
- **Verification**: Dry-run byte estimates, partition-pruning `EXPLAIN` plans, Time Travel / snapshot retention checks, `dbt test` + lineage checks (`dbt ls --select model+`).
