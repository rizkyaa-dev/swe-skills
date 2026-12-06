# NoSQL, Distributed SQL & OLAP Migration Reference

Apply this reference when the reviewed scope uses **MongoDB**, **DynamoDB**, **Cassandra / ScyllaDB**, **CockroachDB**, **TiDB / Vitess**, **Google Spanner**, or **ClickHouse / analytical stores**.

---

## 1. Schema-on-Read & Dual-Shape Evolution

- **No global atomic schema switch**: In schema-on-read and distributed systems, old and new document/row shapes coexist during rollout.
- **Standard Expand / Contract pattern**:
  1. **Expand**: Add `schemaVersion` (or optional fields) and deploy **dual-read** (reader tolerates both old `v1` and new `v2` shapes) + **dual-write** (or write `v2` while keeping `v1` fallback).
  2. **Backfill**: Run a cursor/key-range throttled, idempotent background backfill upgrading `v1` records to `v2` (setting `schemaVersion = 2`).
  3. **Contract**: Once 100% of records and active readers are on `v2`, remove `v1` fallback code and optionally drop legacy fields.

---

## 2. MongoDB

- **Index builds**: Modern MongoDB (4.2+) uses hybrid index builds that hold brief exclusive locks at the **start and end** of the build. On large collections, build indexes on secondaries or during low-traffic windows, and verify replica set oplog headroom.
- **Unique indexes on dirty data**: Creating a `unique: true` index fails if duplicates exist. Profile and deduplicate via aggregation before creating the unique index.
- **`$jsonSchema` validator staging**: Never apply a strict `$jsonSchema` validator (`validationLevel: "strict"`, `validationAction: "error"`) before backfilling existing documents—stage with `validationLevel: "moderate"` and `validationAction: "warn"` first.
- **Transaction & BSON limits**: Multi-document transactions time out (`60s` default) and have oplog/memory limits; never run full-collection backfills inside a MongoDB transaction. Respect the `16MB` BSON document limit when embedding new arrays/subdocuments.

---

## 3. DynamoDB & Wide-Column Stores (Cassandra / ScyllaDB)

- **Immutable Primary Keys (PK / SK)**: You cannot alter a table's partition key or sort key in place. Changing key design requires creating a new table (or GSI), enabling **dual-write + DynamoDB Streams backfill**, verifying parity, and cutting over reads.
- **GSI & throughput throttling**: DynamoDB allows **only one GSI creation/deletion per `UpdateTable` call**. Backfilling a new GSI consumes table WCU/RCU—provision capacity or autoscale headroom before adding GSIs to hot tables, and watch for hot-partition keys.
- **Cassandra / ScyllaDB**:
  - Never drop and re-add a column with a **different type** (breaks existing SSTables/tombstones).
  - Massive `DELETE` or TTL backfills generate **tombstones** that cause read latency spikes and timeouts (`TombstoneOverwhelmingException`); throttle deletes and respect `gc_grace_seconds`.

---

## 4. Distributed SQL & OLAP (CockroachDB, TiDB, Vitess, ClickHouse)

- **Distributed SQL (`CockroachDB`, `TiDB`, `Spanner`)**:
  - Schema changes execute as **asynchronous online schema-change jobs** across nodes (`SHOW JOBS;` / `ADMIN SHOW DDL JOBS;`). Mixing DDL and dependent DML in the same transaction or assuming instant global visibility can fail or stall.
  - Adding indexes/constraints still triggers distributed backfill jobs—monitor CPU, disk, and replication/Raft latency.
- **Vitess (`VSchema` & Online DDL)**: Sharded keyspaces require `VSchema` updates alongside SQL DDL; use Vitess Online DDL (`--ddl_strategy=vitess` / `gh-ost`) rather than raw uncoordinated `ALTER` across shards.
- **ClickHouse**:
  - `ALTER TABLE ... UPDATE` and `ALTER TABLE ... DELETE` are **heavy asynchronous mutations** that rewrite entire data parts (`system.mutations`). Avoid frequent row-level mutations; prefer `ReplacingMergeTree` appends, partition drops (`ALTER TABLE ... DROP PARTITION`), or creating a new table with the target `ORDER BY` / `PARTITION BY` and exchanging atomically (`EXCHANGE TABLES`).
  - Adding columns with `DEFAULT` is cheap (metadata), whereas `MATERIALIZE COLUMN` triggers heavy background part rewrites.

---

## 5. False-Safety Traps & Verification Tools

- **Traps**: Deploying strict MongoDB `$jsonSchema` validation before backfilling existing documents; running large MongoDB backfills inside a single transaction; triggering unthrottled DynamoDB GSI backfills that starve live table WCU/RCU; dropping and re-adding Cassandra columns with a different type; using frequent ClickHouse `ALTER UPDATE/DELETE` mutations on high-volume tables.
- **Inspection & monitoring**: `db.currentOp()` / `rs.status()` (MongoDB), DynamoDB CloudWatch `ThrottledRequests` / `ConsumedWriteCapacityUnits`, `SHOW JOBS;` (CockroachDB), `ADMIN SHOW DDL JOBS;` (TiDB), `system.mutations` (ClickHouse).
