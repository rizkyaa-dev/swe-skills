# Managed, Backend, and Dynamic Runtimes Reference

Apply this reference when the reviewed scope includes **Go, Java/Kotlin/Scala (JVM), C#/F# (.NET), Python, JavaScript/TypeScript (Node.js, Deno, Bun), PHP, Ruby, or Elixir/Erlang**.

Apply R-SEC-08 to the tool examples below. Check project code execution, dependency resolution, and registry access against the review scope.

---

## 1. Universal Multi-Language Runtime Pitfalls

- **Rooted paths in join helpers.** Interpret Python `os.path.join` and .NET `Path.Combine` under the target OS's path rules. A rooted or absolute argument can change how the base is used. When other users can modify intermediate directories, verify containment at the open operation using the [filesystem reference](os-cli-ci-iac-and-sandboxes.md).
- **Single-threaded async `await` TOCTOU**: In Node/TS, Python `asyncio`, and Dart, code without OS threads still races across `await` suspension points! Checking balance/quota/ownership before an `await` and mutating state after it allows concurrent requests on the same event loop to double-spend or bypass limits unless guarded by atomic DB predicates/transactions or per-key locks.
- **Floating-point financial/quota drift**: Using IEEE-754 `float`/`double`/`number` for money, fees, shares, or access quotas enables rounding accumulation and negative-zero/NaN/Infinity edge cases (`NaN` comparisons return `false`, bypassing `if (amount < 0)` checks! Always require positive allowlist checks `amount > 0 && Number.isFinite(amount)` and integer minor-units or `Decimal`/`BigDecimal`).
- **Structured query operator injection**: Passing parsed JSON/query objects directly into ORM/ODM filters (MongoDB `{$gt: ""}`, Prisma/Sequelize/Eloquent array/object values where a scalar string was expected) when input schema types are not enforced.

---

## 2. Language-Specific High-Risk Sinks & Footguns

### Go
- **Concurrency & memory**: Concurrent map read/write panics (`fatal error: concurrent map writes`), goroutine data races on shared slices/structs/interfaces, loop-variable capture (Go `< 1.22`), unclosed `resp.Body`/`sql.Rows` exhaustion.
- **Web & network**: `text/template` used instead of context-aware `html/template`; `http.Client` following cross-origin redirects while preserving custom sensitive headers or reaching internal cloud metadata IPs; `http.DefaultServeMux` exposing `/debug/pprof` if `net/http/pprof` is imported anywhere.
- **Paths and archives.** `filepath.Join` and `filepath.IsLocal` work on path syntax. For filesystem access beneath a trusted directory, check the actual operation and its link-handling guarantees, for example when using Go's `os.Root`.
- **Verification tools**. `go test -race ./...`, `govulncheck ./...`, `go vet ./...`.

### JVM (Java, Kotlin, Scala)
- **Deserialization & lookups**: `ObjectInputStream.readObject`, XMLDecoder, XStream, Kryo, SnakeYAML (`new Yaml()` without `SafeConstructor`), Jackson `enableDefaultTyping` / polymorphic types, Fastjson autoType, JNDI `InitialContext.lookup` (RMI/LDAP/DNS).
- **Expression & template injection**: Spring SpEL (`SpelExpressionParser` on `SimpleEvaluationContext` vs unrestricted `StandardEvaluationContext`), OGNL, MVEL, Freemarker/Velocity/Thymeleaf view-name or fragment expression injection.
- **XML & archives**: XXE when external DTDs/entities are enabled on `DocumentBuilderFactory`, `SAXParserFactory`, `XMLInputFactory`, or `TransformerFactory`; `ZipEntry.getName()` written without normalized base-directory check (`ZipSlip`).
- **Framework bypasses**: Spring `@PreAuthorize` / `@Transactional` ignored on internal `this.method()` self-invocation (bypasses AOP proxy!); route matcher discrepancies (`requestMatchers` trailing slash / servlet path differences).
- **Verification tools**. `./gradlew dependencyCheckAnalyze` / `mvn test`, lockfile/BOM version inspection.

### .NET (C#, F#)
- **Deserialization**: `BinaryFormatter`, `SoapFormatter`, `NetDataContractSerializer`, `LosFormatter`, `ObjectStateFormatter`, or Newtonsoft.Json `TypeNameHandling` != `None` without a strict `ISerializationBinder` allowlist.
- **Data & web**: EF Core `FromSqlRaw` / Dapper string interpolation (note: EF Core `FromSql` / `FromSqlInterpolated` parameterizes `FormattableString`, whereas `string` concatenation into `FromSqlRaw` injects SQL); ASP.NET Core controller `[Authorize]` overridden by action `[AllowAnonymous]`; mass-binding/overposting on entity models instead of scoped DTOs; `Path.Combine` rooted-second-arg reset.
- **Verification tools**. `dotnet list package --vulnerable --include-transitive`, `dotnet test`.

### Python
- **Execution & deserialization**: `pickle`/`cPickle`/`dill`/`shelve`/`marshal`/`torch.load` (without `weights_only=True`), `yaml.load` without `SafeLoader`, `eval`/`exec`, `subprocess` with `shell=True`.
- **Templates, formatting & paths**: Jinja2 `Template(user_str)` SSTI or `autoescape=False`; `user_str.format(...)` reading `.__class__` / `.__globals__` attributes; `os.path.join` absolute-path reset; `tarfile.extractall` without `filter='data'` (Python 3.12+) or member validation; Django `extra()`/`RawSQL`/`mark_safe`; FastAPI/Pydantic response models leaking internal DB fields when `response_model` is omitted and full ORM objects are returned.
- **Verification tools**. `pip-audit` / `uv run pytest`, `bandit` (triage as `E0` candidates only).

### JavaScript / TypeScript (Node.js, Deno, Bun)
- **Object & runtime hazards**: Prototype pollution via recursive merge/clone/path-set (`__proto__`, `constructor.prototype`); `node:vm` / `vm2` treated as untrusted-code sandboxes (not security boundaries—require isolated processes/containers or WebAssembly/QuickJS isolates); ReDoS blocking the event loop.
- **Type confusion at runtime**: TypeScript types vanish at runtime! Without runtime schema validation (`zod`/`valibot`/`ajv`/explicit `typeof`), `req.body.token` may arrive as an array `["x"]` or object `{"$ne": null}`, breaking `.length`, SQL/ORM builders, or crypto helpers.
- **SSR & full-stack leaks**: Passing full user/tenant database records from Server Components / loaders (`getServerSideProps`, Next.js RSC props, Remix/SvelteKit loaders) into client components—serialized into HTML payload even if never rendered visually! Next.js Server Actions (`"use server"`) are public HTTP endpoints requiring full authentication, authorization, and input validation inside each exported action.
- **Dependency and test commands.** `npm audit --omit=dev` sends dependency metadata, including package names and versions, to the configured registry. For pnpm production dependencies, use `pnpm audit --prod`. Check the destination before either online audit. `npm test` runs project-defined scripts under the process's permissions.

### PHP & Ruby & Elixir
- **PHP**: Loose equality (`==`, `!=`, `in_array(..., strict: false)`, `switch`) causing type-juggling bypasses; `unserialize()` without `allowed_classes => false`; stream wrappers (`phar://`, `php://filter`) in file functions; Laravel `$guarded = []` with `$request->all()`, unallowlisted column names in `orderBy($sort)` / `where($col, $val)` (SQL identifier/JSON-arrow injection in older versions!), `DB::raw`/`whereRaw`, Livewire component `#[Locked]` omissions or missing `authorize()` inside public action methods. (`composer audit`, `php artisan test`).
- **Ruby**: `Marshal.load`, `YAML.load` (unsafe Psych), `Kernel#open` / `IO.read` starting with `|` executing shell commands (use `File.open` / `URI.open` safely), `send`/`public_send` arbitrary method invocation, `constantize` class instantiation, Rails `params.permit!` mass assignment, `ERB.new(user_input)`. (`bundle audit`, `bundle exec rspec`).
- **Elixir / BEAM**: `String.to_atom` on untrusted input exhausting the non-GC atom table (use `String.to_existing_atom`); `:erlang.binary_to_term(bin)` without `[:safe]`; Ecto `fragment(...)` with interpolated strings; Phoenix LiveView handling `handle_event` params without re-checking socket user/tenant authorization (`mix deps.audit`, `mix sobelow` as `E0`, `mix test`).
