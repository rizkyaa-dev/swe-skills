# NoSQL OLTP Migration Reference

Apply this reference when the reviewed scope uses **MongoDB**, **Cloud Firestore / Firebase RTDB**, **DynamoDB**, **Cassandra / ScyllaDB**, or **Redis / Valkey**.

---

## 1. Universal Schema-on-Read Expand / Contract

1. **Expand**: Add `schemaVersion` (or optional fields) and deploy **dual-read** (tolerate `v1` and `v2`) + **dual-write**.
2. **Backfill**: Run a cursor/key-range throttled, idempotent background backfill upgrading `v1` records to `v2`.
3. **Contract**: Only after zero `v1` readers/writers remain, drop legacy fallback code and fields.

---

## 2. MongoDB

- **Index builds**: Hybrid builds hold brief locks at start and end. Rolling index builds require taking each secondary **offline as standalone** (replica-set secondaries reject `createIndex`) and **cannot safely build `unique: true` indexes**—deduplicate via aggregation first and build via primary/maintenance window.
- **Validators & limits**: Stage `$jsonSchema` with `validationLevel: "moderate"`, `validationAction: "warn"` before enforcing `"strict"` / `"error"`. Respect 60s transaction timeout and 16MB BSON limit; never run full-collection backfills in one transaction.
- **Banned & 3 AM**: Ban `dropDatabase()` / `drop()` on non-disposable DBs; inspect/abort via `db.currentOp()` / `db.killOp()`.

---

## 3. Cloud Firestore & Firebase Realtime Database

- **Strict rollout order**: **Composite Indexes (`READY`) → Dual-Shape Security Rules → Dual-Read/Write Clients → Throttled Backfill → Contract**.
- **Mobile client version lag**: Un-updated `N-1`/`N-2` mobile apps remain live for weeks/months—tightening Security Rules or dropping legacy fields prematurely breaks live users.
- **Write & hotspot limits**: Active limits are **10 MiB** max batched write payload (the 500-op cap was removed in Mar 2023; 500 remains for field transforms per doc), ~1 write/sec sustained per doc, and `500/50/5` hotspot ramp on sequential keys. Ban `firebase firestore:delete --all-collections` on non-disposable targets.

---

## 4. DynamoDB & Wide-Column Stores (Cassandra / ScyllaDB)

- **DynamoDB**:
  - Primary keys (`PK`/`SK`) are immutable—key changes require a new table (or GSI) + dual-write + Streams backfill + parity check.
  - Only **1 GSI creation/deletion per `UpdateTable`**. GSI backfills consume **both base-table RCU and GSI WCU**; if the GSI throttles, it applies **back-pressure throttling that stalls base-table writes**! Monitor `ThrottledRequests` and watch for hot partitions.
- **Cassandra / ScyllaDB**:
  - **Never run concurrent DDL** across nodes (causes **schema disagreement**).
  - Never drop and re-add a column with a different type (breaks SSTables/tombstones). Throttle `DELETE`/TTL backfills to avoid `TombstoneOverwhelmingException` (`gc_grace_seconds`).

---

## 5. Redis & Valkey

- **Key versioning over in-place mutation**: Bump key prefixes (`v2:entity:{id}`) or support dual-deserialization in readers before retiring `v1`.
- **Memory headroom**: Dual-writing persistent keys temporarily **doubles RAM**—verify `maxmemory` and `maxmemory-policy` (`noeviction` errors vs. silent `allkeys-lru` evictions).
- **Banned commands**: Never run `KEYS *` (blocks the single-threaded event loop—use cursor-bounded `SCAN` with `COUNT`), `FLUSHDB`, or `FLUSHALL` on non-disposable targets.
