# Search & Standalone Vector Database Migration Reference

Apply this reference when the reviewed scope uses **Elasticsearch / OpenSearch** or **Standalone Vector Databases** (`Qdrant`, `Pinecone`, `Milvus`, `Weaviate`). *(For `pgvector`, use [postgresql.md](postgresql.md).)*

---

## 1. Search Engines (`Elasticsearch` / `OpenSearch`)

- **Immutable field mappings**: Existing field types and analyzers cannot be changed in place. Always use the **Alias-Swap** pattern:
  1. Create a new versioned index (`items_v2`) with updated mappings/settings (`dynamic: strict` or explicit index templates to prevent mapping explosion).
  2. Enable **dual-write** (or CDC/outbox sync) to `items_v2` alongside `items_v1`.
  3. Run throttled `_reindex` (`slices=auto`, `requests_per_second=...`) with **mandatory concurrency guards**:
     - Set **`op_type: "create"`** (or **`version_type: "external"`** with monotonic version numbers) + **`conflicts: "proceed"`**, AND track/replay deletes (outbox/tombstones). Without this, stale `v1` documents from `_reindex` silently overwrite newer `v2` live writes and resurrect deleted docs!
  4. Verify document counts, query parity, and latency on `items_v2`.
  5. Atomically swap the read/write alias in one `_aliases` call (`remove` `items_v1` + `add` `items_v2`).
  6. Retain `items_v1` briefly for instant alias-back rollback, verify `_snapshot`, then delete `items_v1`.
- **Banned & 3 AM**: Ban unguarded `DELETE /<index>` before alias cutover and verified `_snapshot`; cancel stalled reindex tasks via `POST _tasks/<task_id>/_cancel`.

---

## 2. Standalone Vector Databases (`Qdrant`, `Pinecone`, `Milvus`, `Weaviate`)

- **Embedding model & dimension changes invalidate everything**: Changing embedding models or vector dimensions breaks existing cosine/dot/L2 similarity and ANN graphs (`HNSW` / `IVF`).
- **Safe parallel migration**:
  1. Create a new versioned collection/index/namespace (`docs_v2`), preserving payload/metadata filter indexes.
  2. Re-embed asynchronously respecting upstream embedding API rate limits and token quotas.
  3. Wait for ANN segment/HNSW indexing readiness (check collection indexing status on Qdrant/Milvus/Pinecone) and validate shadow recall parity before cutover.
  4. Cut over query readers, retain `v1` briefly for instant rollback, then retire `v1`.
