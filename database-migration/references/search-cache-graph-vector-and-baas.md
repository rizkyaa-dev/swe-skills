# Search, Cache, Graph, Vector & BaaS Migration Reference

Apply this reference when the reviewed scope uses **Elasticsearch / OpenSearch**, **Cloud Firestore / Firebase RTDB**, **Redis / Valkey**, **Neo4j**, or **Vector Databases** (`pgvector`, `Qdrant`, `Pinecone`, `Milvus`, `Weaviate`).

---

## 1. Search Engines (`Elasticsearch` / `OpenSearch`)

- **Immutable field mappings**: Existing field types/analyzers cannot be changed in place. Use the **Alias-Swap** pattern:
  1. Create a new versioned index (`items_v2`) with updated mappings/settings.
  2. Enable dual-write (or capture changes via CDC/outbox) and run throttled `_reindex` (`slices=auto`, `requests_per_second=...`).
  3. Verify document counts, sampling parity, and query plans on `items_v2`.
  4. Atomically swap the read/write alias in one `_aliases` request (`remove` `items_v1` + `add` `items_v2`).
  5. Retain `items_v1` briefly for instant alias-back rollback before deletion.
- **Guards**: Prefer `dynamic: strict` (or explicit index templates) to prevent mapping explosion; never delete an active index before alias cutover and verified `_snapshot`.

---

## 2. Firebase / Mobile BaaS (`Cloud Firestore` / `Realtime Database`)

- **Strict rollout sequence**: **Deploy Composite Indexes (wait until `READY`) → Deploy Dual-Shape Security Rules → Roll Out Dual-Read/Write Clients → Run Throttled Backfill → Contract**.
- **Mobile client version lag**: Un-updated `N-1`/`N-2` mobile apps remain active for weeks or months—tightening Security Rules or dropping legacy fields prematurely breaks live users.
- **Write & hotspot limits**: Respect ~1 write/sec sustained per document, 500 ops / 10MB per batched write, and `500/50/5` hotspot ramp-up on sequential keys. Ban unguarded `firebase firestore:delete --all-collections` on non-disposable projects.

---

## 3. Key-Value & Cache Stores (`Redis` / `Valkey`)

- **Key versioning over in-place mutation**: Change serialization formats by bumping key prefixes/namespaces (`v2:session:{id}`) or supporting dual-deserialization in readers before retiring `v1`.
- **Memory & eviction headroom**: Dual-writing persistent Redis keys temporarily **doubles RAM usage**—verify `maxmemory` and `maxmemory-policy` (`noeviction` errors vs. silent `allkeys-lru` evictions).
- **Banned commands**: Never run `KEYS *` (blocks the single-threaded event loop—use cursor-bounded `SCAN` with `COUNT`), `FLUSHDB`, or `FLUSHALL` on non-disposable targets.

---

## 4. Graph Databases (`Neo4j` / Cypher)

- **Expand / Contract**: Introduce new node labels, properties, or relationship types alongside old ones; batch backfills using `CALL { ... } IN TRANSACTIONS OF 1000 ROWS` (avoiding single-transaction heap/page-cache OOM).
- **Constraints & online indexes**: Deduplicate conflicting nodes/properties before creating `UNIQUE` or `NODE KEY` constraints, and wait for `SHOW INDEXES` (`POPULATING` → `ONLINE`) before cutting over queries.

---

## 5. Vector Databases (`pgvector`, `Qdrant`, `Pinecone`, `Milvus`, `Weaviate`)

- **Embedding model / dimension changes invalidate everything**: Changing vector dimensions or embedding models breaks existing similarity scores and ANN graphs (`HNSW` / `IVFFlat`).
- **Safe parallel migration**: Add a new collection/namespace or parallel column (`embedding_v2`), re-embed asynchronously respecting upstream model rate limits, build the ANN index (`CREATE INDEX CONCURRENTLY` with adequate `maintenance_work_mem` on `pgvector`; check segment indexing status on Qdrant/Milvus), cut over query readers, then retire `v1`.

---

## 6. False-Safety Traps

- Deleting an Elasticsearch index before verifying the atomic `_aliases` swap.
- Shipping Firestore queries before composite index builds reach `READY`.
- Running `KEYS *` or unthrottled Redis dual-writes near `maxmemory`.
- Overwriting vector embeddings in place while `N-1` readers still query with the old embedding model.
