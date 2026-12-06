# Cloud Warehouses, OLAP & Lakehouse Migration Reference

Apply this reference when the reviewed scope uses **Google BigQuery**, **Snowflake**, **Amazon Redshift**, **ClickHouse**, **Delta Lake / Apache Iceberg / Databricks**, or **dbt**.

---

## 1. Analytical Consumer Blast-Radius

- **Downstream consumers**: Warehouse/OLAP tables feed BI dashboards, SQL views, ML feature pipelines, and reverse-ETL syncs. Silent changes to column names, types, nullability, or row grain corrupt analytics without immediate app errors.

---

## 2. Cloud Data Warehouses & ClickHouse

- **Google BigQuery**:
  - Incompatible type, partition, or clustering changes require creating a new table, backfilling, and swapping via an authorized view or atomic table replacement (preserve IAM policies, labels, and KMS keys).
  - Always enforce `--dry_run` byte estimates and `maximum_bytes_billed` cost guards on backfills.
- **Snowflake**:
  - Use **Zero-Copy Cloning** (`CREATE TABLE ... CLONE ...` / `CREATE DATABASE ... CLONE ...`) as an instant `Disposable` (`V3`) validation target and pre-change backup.
  - Verify `DATA_RETENTION_TIME_IN_DAYS` (Time Travel) before destructive DDL.
  - **Exact `SWAP WITH` mechanics**: Grants and Streams bind to the **physical table ID**—`ALTER TABLE prod SWAP WITH staging` causes `prod` to lose grants (unless `COPY GRANTS` was applied) and causes Streams to silently follow the old physical table! **Dynamic Tables require `ALTER DYNAMIC TABLE ... SWAP WITH ...`**.
- **Amazon Redshift**:
  - Altering `DISTKEY` or `SORTKEY` triggers background redistribution or deep copy (verify disk headroom and locks). Watch `DROP ... CASCADE` destroying non-late-binding views; run `VACUUM` and `ANALYZE` after heavy backfills.
- **ClickHouse**:
  - `ALTER TABLE ... UPDATE` / `DELETE` are heavy asynchronous part-rewriting mutations (`system.mutations`). Prefer `ReplacingMergeTree` appends, `DROP PARTITION`, or table replacement.
  - **`EXCHANGE TABLES` engine support**: `EXCHANGE TABLES a AND b` works on **`Atomic`**, **`Replicated`**, and **`Shared`** (ClickHouse Cloud) database engines (not legacy `Ordinary`). `MATERIALIZE COLUMN` rewrites all parts.

---

## 3. Lakehouse Formats (`Delta Lake`, `Apache Iceberg`) & `dbt`

- **Parquet / ORC immutability**: Renaming or dropping columns requires Column Mapping (`delta.columnMapping.mode = 'name'` or Iceberg field-ID evolution) or file rewrites—verify **every** reader engine (Spark, Trino, DuckDB, Snowflake, BigQuery) supports the protocol version before upgrading `minReaderVersion`/`minWriterVersion`.
- **Time-travel retention**: Never run `VACUUM ... RETAIN 0 HOURS` on non-disposable tables (destroys time-travel rollback and breaks concurrent readers).
- **`dbt`**:
  - Treat `dbt run --full-refresh` on large or irreplaceable incremental tables (where raw events expired) as a destructive Hard-Gate operation requiring explicit human approval (`R-DB-02`, `R-DB-03`).
  - Enforce `contract: { enforced: true }` on public marts, set explicit `on_schema_change` (`fail` or `append_new_columns` over blind `sync_all_columns`), and verify downstream lineage (`dbt ls --select <model>+`) on an isolated dev/clone schema.
