# Technical Privacy Controls & Regulatory Mapping Reference

Read this reference when implementing concrete redaction, field encryption, searchable blind indexing, account erasure/anonymization with ledger retention, LLM/RAG privacy filters, or mapping technical controls to **UU PDP (Indonesia), GDPR, CCPA/CPRA, PCI-DSS, or HIPAA**.

> Engineering scope note: These mappings translate regulatory obligations into software architecture invariants; treat jurisdictional retention periods and legal-basis selection as product/legal inputs rather than inventing statutory numbers.

---

## 1. Cross-Language Redaction & Serialization Patterns

Enforce redaction structurally at serialization and logging boundaries rather than relying on developers to remember manual string masking at every call site:

- **Domain Value Objects / Wrapper Types**: Wrap `Email`, `Phone`, `NationalId`, `AccessToken`, and `TaxId` in dedicated types overriding string/debug formatting (`fmt.Stringer` / `slog.LogValuer` in Go, `custom Debug`/`Display` in Rust, `__repr__`/`__str__` in Python, `toString()` in Kotlin/Java/C#/Dart, `JsonSerializable` in PHP/TS) to emit `[REDACTED]` or masked forms (`b***@example.com`, `****6789`) by default.
- **Logger & Telemetry Pipelines**:
  - **Node.js / TypeScript**: Configure Pino `redact: { paths: ['req.headers.authorization', '*.password', '*.nik', '*.email', '*.token'], censor: '[REDACTED]' }` or Winston format sanitizers.
  - **Python**: Attach a `logging.Filter` or `structlog` processor scrubbing sensitive keys/patterns before handlers emit records; set FastAPI `response_model` explicitly so ORM columns never serialize implicitly.
  - **PHP / Laravel**: Populate `$hidden` on Eloquent models, use explicit `JsonResource` projections, strip sensitive keys in `bootstrap/app.php` exception context, and avoid `Log::info($request->all())`.
  - **JVM / .NET**: Use Jackson `@JsonProperty(access = WRITE_ONLY)` / `@JsonIgnore` or dedicated response DTOs; configure Serilog destructuring policies (`[NotLogged]`).
  - **Flutter / Mobile / Browser**: Configure Sentry/Crashlytics `beforeSend` hooks to strip headers, cookies, request bodies, and user PII; mask sensitive inputs during screen-capture/app-switcher snapshots (`FLAG_SECURE` on Android, snapshot overlay on iOS); never pass PII or tokens in URL query parameters (`?email=...&token=...` leaks into proxy, CDN, browser history, and `Referer` headers).

---

## 2. Field Encryption, Blind Indexing & Pseudonymization vs. Anonymization

### Searchable Encrypted PII (`T2` Fields like NIK / KTP / SSN / Bank Account)
- **Confidentiality**: Encrypt the value using AEAD (`AES-256-GCM` or `XChaCha20-Poly1305`) with a unique random nonce/IV per write, Managed KMS/envelope key, and key-version prefix (`v1:<nonce>:<ciphertext>:<tag>`) so keys can rotate cleanly. Bind the owning record/tenant context (`table + column + tenant_id`) as AEAD Associated Data (`AAD`) to block ciphertext cut-and-paste across rows!
- **Exact-Match Lookup (Blind Index)**: Because randomized AEAD ciphertext cannot be queried with `WHERE nik = ?`, store a companion column `nik_bidx = HMAC-SHA256(blind_index_secret_key, canonicalize(nik))` (or truncated/key-stretched HMAC for low-entropy domains). Keep `blind_index_secret_key` separate from the encryption key. Never use AES-ECB or unsalted `SHA-256(nik)`.

### Pseudonymization vs. True Anonymization
- **Pseudonymization (Still Personal Data!)**: Replacing a name with `user_id`, a reversible token, or `SHA-256(email)` (even with a server-held secret key). Because low-entropy domains (`~10^9` phone numbers or national IDs) can be enumerated or re-linked via the key/join table, pseudonymized data remains in scope of GDPR and UU PDP.
- **True Anonymization (Irreversible)**:
  1. Direct identifiers (`name`, `email`, `phone`, `nik`, `ip`, `device_id`) are overwritten with `NULL` or random non-derivable tombstones (`deleted-<random_uuid>@invalid.local` only when unique DB constraints require a placeholder).
  2. Quasi-identifiers (exact birth timestamp, exact GPS coordinates, rare zip+occupation combos) are generalized/bucketed or perturbed so single individuals cannot be singled out.
  3. Per-subject encryption keys (when using crypto-shredding) are permanently destroyed.

---

## 3. Right-to-Erasure with Legal Ledger Retention (Split-Lifecycle Pattern)

Real systems often face both a **Right to Erasure** request and a **mandatory tax/accounting/anti-fraud retention law** (e.g., keeping paid invoices or financial ledger entries). Never solve this by silently ignoring deletion (`is_deleted = true` on everything) or by `ON DELETE CASCADE` destroying financial books:

1. **Immediate Purge Surface**: Delete session tokens, push tokens, saved addresses, draft carts, preferences, profile avatars/documents in object storage, Redis cache keys, search/Elasticsearch documents, and vector embeddings.
2. **Account Tombstone**: Scrub mutable profile columns on `users` (`email`, `phone`, `full_name`, `avatar_url`, OAuth subject links, password hash), revoke active sessions, and record `erased_at` + minimal non-PII erasure receipt ID.
3. **Restricted Archival Ledger**: Keep strictly required tax/ledger records in an access-restricted archival state with `retention_reason` (e.g., `tax_invoice_statute`) and `retain_until` timestamp, stripped of non-mandatory profile fields, excluded from normal application/marketing queries, and purged automatically by an idempotent TTL job once `retain_until` passes.

---

## 4. AI, LLM, and RAG Privacy Controls

- **Pre-Egress Redaction**: Strip or placeholder-tokenize `T1`/`T2`/`T3` fields before sending text, logs, or documents to external LLM APIs unless explicitly authorized under a zero-data-retention / no-training processor contract.
- **Tenant-Scoped Retrieval (RAG)**: Enforce mandatory metadata predicates (`tenant_id`, `owner_id`, ACL group) inside the vector/search query itself—never retrieve globally across tenants and rely on the LLM prompt to "ignore other users' data".
- **Memory & Conversation Purge**: Include LLM conversation histories, cached embeddings, and extracted agent memories in user export and erasure workflows.

---

## 5. Regulatory-to-Engineering Quick Map

| Framework | Key Statutory Concept | Concrete Engineering Requirement |
|---|---|---|
| **Indonesia UU PDP (No. 27/2022)** | *Data Pribadi Umum* vs *Spesifik* (Pasal 4); Consent, Access, Correction, Erasure, Withdrawal, Processing Delay/Objection; Cross-border transfer safeguards; Breach notification readiness. | Classify `T1` vs `T2` (health, biometrics, genetics, crime, children, personal finance); versioned consent + real-time withdrawal propagation; verifiable erasure + archival split; processor/region inventory; tamper-evident access & breach-forensics audit logs. |
| **GDPR / UK GDPR** | Art. 5 (Minimization, Storage Limitation), Art. 6/7/9 (Lawful Basis, Special Categories), Art. 15–20 (Access, Rectification, Erasure, Portability), Art. 25/32 (Privacy by Design, Crypto). | Purpose-bound schemas, automated TTL purge jobs, machine-readable scoped JSON/CSV export, AEAD + AAD + blind indexing, processor egress controls. |
| **CCPA / CPRA** | Right to Know, Delete, Correct, Opt-Out of Sale/Sharing (`GPC` signal), Limit Sensitive PI. | Honor opt-out/Global Privacy Control flags before firing ad/analytics trackers; suppress third-party egress on opted-out subjects; scoped subject export & deletion. |
| **PCI-DSS** | Cardholder Data (`PAN`, `CVV`/`CVC`, `PIN`, track data). | **Never** store CVV/PIN post-authorization under any circumstance; delegate card capture/storage to PCI-compliant tokenization iframes/vaults; mask PAN to at most first 6 / last 4 digits where display is required. |
| **HIPAA (PHI)** | Protected Health Information (`T2`), Minimum Necessary, Access Audit Controls. | Strict RBAC/ABAC per care/tenant relationship, encryption in transit & at rest, immutable read/export/mutation audit trail recording `who`, `patient_ref`, `when`, and `purpose`. |
