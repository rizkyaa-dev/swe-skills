# Databases, Caching, Backpressure, and OpenTelemetry Reference

Read this reference when optimizing database queries/indexes, designing bounded caches with stampede protection, bounding async/stream concurrency, or instrumenting production logs, metrics, and distributed traces.

---

## 1. Database & Query Optimization Across Engines

- **Execution Plan Verification**:
  - **PostgreSQL**: `EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)`—for `INSERT`/`UPDATE`/`DELETE`, wrap strictly inside `BEGIN; EXPLAIN ANALYZE ...; ROLLBACK;` on a safe non-production/disposable instance, or use `EXPLAIN` (without `ANALYZE`) when mutation cannot be safely rolled back. Watch for `Seq Scan` with high `Rows Removed by Filter`, external disk sorts, nested-loop explosions from stale statistics, and high `shared read` / buffer churn.
  - **MySQL**. Use `EXPLAIN FORMAT=JSON SELECT ...` for the estimated plan. On versions that support it, `EXPLAIN ANALYZE SELECT ...` executes the query and reports actual timings and rows.
  - **MariaDB**. Use `EXPLAIN FORMAT=JSON SELECT ...` for the estimated plan. `ANALYZE FORMAT=JSON SELECT ...` executes the query and reports runtime statistics. Use plain `EXPLAIN` for writes during an audit because `ANALYZE UPDATE` and `ANALYZE DELETE` modify data.
  - **SQLite**. Use `EXPLAIN QUERY PLAN SELECT ...` to inspect scans and index searches. Read the current journal mode with `PRAGMA journal_mode`. Enabling WAL changes the database persistently. Evaluate WAL and batched transactions on a disposable copy when tuning write throughput is in scope.
  - **MongoDB**: `.explain("executionStats")` (`COLLSCAN` vs `IXSCAN`, `totalDocsExamined` >> `nReturned`).
- **Indexing & Query Shape**:
  - Order composite B-tree index columns by **Equality predicates first → Sort (`ORDER BY`) columns → Range predicates** when eliminating sorts or serving `ORDER BY ... LIMIT` queries; switch to **Equality → Range → Sort** when the range predicate is highly selective and avoids scanning large row sets (verify both shapes with `EXPLAIN`). Ensure sargable predicates (avoid wrapping indexed columns in functions like `LOWER(col)` or `DATE(created_at)` without a matching expression/functional index).
  - On large live production tables, build indexes non-blockingly (`CREATE INDEX CONCURRENTLY` in PostgreSQL; `ALGORITHM=INPLACE, LOCK=NONE` in MySQL where supported) rather than plain `CREATE INDEX` that blocks concurrent writes.
  - Replace deep `OFFSET N LIMIT K` pagination (`O(N + K)` row scan degradation) with **keyset / cursor pagination** (`WHERE (created_at, id) < (:last_ts, :last_id) ORDER BY created_at DESC, id DESC LIMIT :k`).
  - Eliminate N+1 queries via batch `WHERE id IN (...)` / `ANY($1)`, joins, or DataLoaders, and project only required columns (`SELECT id, status` rather than `SELECT *` carrying large JSON/BLOB columns).
- **Connection Pooling**: Reuse singleton connection pools (`pgxpool`, `HikariCP`, `SQLAlchemy QueuePool`, `Prisma`) sized to downstream CPU/disk concurrency rather than spawning unbounded connections per worker/serverless invocation.

---

## 2. Caching, Stampede Defense & Backpressure Patterns

- **Cache eviction and freshness**. Bound growing caches by entries or bytes. Use TTL when entries must expire with age. Size-based eviction and expiry address separate requirements.
- **Cache stampede mitigation**. Choose the mechanism for the miss pattern.
  1. **Request Coalescing (`singleflight`)**: Deduplicate concurrent in-flight fetches for the same key within a process (`golang.org/x/sync/singleflight`, per-key in-flight `Promise`/`Future` map in Node/Python/Dart/Rust/JVM—always clean up the in-flight entry in `finally`!).
  2. **TTL jitter**. Spread expirations across keys while staying within the maximum allowed age. Concurrent misses for a single key still need refresh coordination.
  3. **Stale-while-revalidate**. If stale reads are acceptable, serve a cached value for a bounded grace period while one refresh per key runs.
  4. **Negative Caching**: Cache confirmed `not found` results briefly (e.g., `5s`–`30s` TTL) when hot misses repeatedly hit the database.
- **Invalidation Contract**: Document exact write paths that invalidate or version keys, maximum acceptable staleness, and fallback behavior if Redis/cache is unreachable (fail open with bounded DB concurrency / circuit breaker so cache outage does not cascade into DB collapse).
- **Streaming and backpressure**. Stream large files, exports, and DB results in bounded chunks and cap concurrent consumers. For lossless delivery, pause the producer when its queue fills and resume when capacity returns. Test with a slow consumer and verify that every accepted item arrives. Propagate cancellation and timeouts when callers disconnect.

---

## 3. Production-Grade Telemetry (`OpenTelemetry`, Logs, Metrics, Traces)

- **Context Propagation (W3C Trace Context)**: Propagate `traceparent` / `tracestate` and request/correlation IDs across HTTP, gRPC metadata, async task spawns, and background queue headers so logs, metrics exemplars, and spans link end-to-end.
- **Metrics Design (RED & USE)**:
  - Track **Rate**, **Errors**, and **Duration** on request/job boundaries, and **Utilization**, **Saturation** (queue depth / pool wait time), and **Errors** on resource pools.
  - Use latency histograms to derive `p50`, `p95`, and `p99`. State where timing starts, include queue wait when measuring end-to-end latency, and count failures, timeouts, and dropped work. A service histogram observes only requests that reach its instrumentation.
  - Enforce **strict low cardinality** on metric labels (`route_template` like `/orders/{id}`, `method`, `status_class`, `error_code`—**never** raw URLs with IDs, `user_id`, `tenant_id` on massive multi-tenant fleets, email, IP, or dynamic error messages).
- **Structured, Non-Blocking, Privacy-Safe Logging**:
  - Emit structured leveled logs (`DEBUG`/`INFO`/`WARN`/`ERROR`) using buffered/asynchronous sinks on hot paths; never leave debug/per-item loop logging enabled at `INFO` in high-throughput loops.
  - Redact secrets, credentials, tokens, and PII from log fields, exception attributes, and span tags.
- **Selective Span Instrumentation**: Instrument service entry/exit, DB/cache/external RPC clients, and major async queue hops; avoid creating spans per loop iteration or trivial in-memory helper function where telemetry allocation overhead exceeds the work itself.
- **Mobile & Client Telemetry**: Complement backend RED/USE metrics with client-side health signals—**Android Vitals** (crash/ANR rate, slow >16ms & frozen >700ms frames, LMK/OOM via `ApplicationExitInfo`, `JankStats`), Web Core Web Vitals (`LCP`/`INP`/`CLS`), and client OpenTelemetry/crash reporters (`opentelemetry-android`, Sentry, Firebase Performance) using the same low-cardinality and PII-redaction rules.
