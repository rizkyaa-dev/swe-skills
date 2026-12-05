 # Language Runtimes, Profilers, and Benchmark Harnesses Reference

Read this reference to select accurate, non-destructive measurement tools, build modes, and runtime-specific optimizations for the active stack.

---

## 1. Universal Measurement Traps Across Languages

- **Never benchmark debug or unoptimized builds**: Rust `cargo test` (unoptimized), C/C++ `-O0`, Flutter `--debug` (JIT + assertions), and browser dev bundles distort CPU and memory by `5x`–`50x`. Always measure release/profile builds (`cargo bench` / `--release`, `-O2`/`-O3 -g`, `flutter run --profile`, production bundler output).
- **Respect JIT warmup and dead-code elimination**: On JVM, .NET, V8/Node, PyPy, and Dart JIT, single-shot cold runs measure classloading/tier-0 compilation unless cold-start latency is the explicit target. Use dedicated harnesses (`JMH`, `BenchmarkDotNet`, `vitest bench`/`mitata`, `pytest-benchmark`, `go test -bench`) that prevent compiler dead-code elimination of unused return values.
- **Control noise and coordinated omission**. Match hardware, datasets, cache state, and load model across runs. For HTTP/RPC traffic that arrives independently, schedule arrivals independently of completions (for example, the `k6` constant-arrival-rate executor, `wrk2`, or `vegeta` with a fixed request rate). Measure delay from the intended arrival and report any scheduled work the generator dropped. For genuinely sequential clients, report the fixed concurrency and the achieved request rate.

---

## 2. Ecosystem-Specific Bottlenecks & Tooling

### Systems & Native (`C`, `C++`, `Rust`, `Zig`, `WebAssembly`)
- **Primary bottlenecks**: Heap allocation churn inside hot loops (`.clone()`, `String`/`Vec` reallocation without `with_capacity`), poor cache locality (pointer-chasing vs contiguous `Vec`/SoA), false sharing across CPU cache lines on shared atomics, unnecessary bounds/UTF-8 re-validation on inner loops, and oversized Wasm binary/linear-memory copies across host bridges.
- **Safe diagnostics**:
  - **Rust**: `cargo bench` (Criterion/divan), `cargo flamegraph`, `DHAT` / `heaptrack`, `RUSTFLAGS="-C force-frame-pointers=yes"` with `perf` / Instruments / Windows `wpr`/`wpa`.
  - **C / C++ / Zig**: Compile with `-O2 -g -fno-omit-frame-pointer` (or MSVC `/O2 /Zi`); profile with Linux `perf`, macOS `sample`/`xctrace`, Windows ETW, `heaptrack`, or Google Benchmark.

### Go
- **Primary bottlenecks**: Heap escapes forcing GC pressure (`interface{}` boxing, closures/slices escaping stack), unbounded goroutine fan-out starving scheduler/downstream pools, lock/channel contention, allocating new `http.Client`/`Transport` or regexes per request, reading full `io.ReadAll` bodies instead of streaming `io.Copy`/`bufio.Scanner`.
- **Safe diagnostics**: `go test -run=^$ -bench=. -benchmem -count=5 ./...` compared via `benchstat`; `go tool pprof` on CPU, `alloc_space`/`inuse_space`, `mutex`, and `block` profiles; `go build -gcflags="-m"` for escape analysis. Constrain fan-out with `errgroup.Group.SetLimit(n)` or weighted semaphores.

### JVM (`Java`, `Kotlin`, `Scala`) & .NET (`C#`, `F#`)
- **Primary bottlenecks**. Check allocation and GC pressure, repeated serializer construction, and ORM lazy-loading N+1 queries. In .NET, `.Result` or `.Wait()` on asynchronous operations can starve the thread pool. On JDK 21–23, blocking inside `synchronized` can pin a virtual thread to its carrier. JDK 24 removed monitor-based pinning in ordinary synchronized code. If pinning is suspected, inspect JFR `jdk.VirtualThreadPinned` events and stack traces, including native frames, before changing locking.
- **Kotlin-specific hot spots**: Blocking I/O on `Dispatchers.Default` (starving CPU pool; offload blocking work to `Dispatchers.IO`), frequent `withContext` hops inside tight loops, unbuffered/unbounded `Flow` backpressure (`buffer`/`conflate`), leaked `CoroutineScope`/`Job`, intermediate `List` churn from eager collection chains (`map().filter()` on large collections vs `asSequence()`; avoid `asSequence()` overhead on tiny lists), accidental `value class` boxing (nullable/generic/interface), and reflection-heavy JSON serializers vs `kotlinx.serialization`.
- **Safe diagnostics**:
  - **JVM / Kotlin**: `JMH` / `kotlinx-benchmark` for microbenchmarks; `Java Flight Recorder (JFR)` or `async-profiler` (CPU + alloc + wall-clock flamegraphs). *(For Android ART apps, see Android Native below—do not assume server HotSpot tooling applies.)*
  - **.NET**: `BenchmarkDotNet` (`[MemoryDiagnoser]`); `dotnet-counters`, `dotnet-trace`, `dotnet-gcdump`. Reuse singleton `HttpClient` / `IHttpClientFactory`.

### JavaScript / TypeScript (`Node.js`, `Deno`, `Bun`), Python, PHP, Ruby & Elixir
- **Node / Deno / Bun**: Single-threaded event-loop blocking (synchronous `fs.*Sync`, `crypto.pbkdf2Sync`, large `JSON.parse`/`stringify`, catastrophic regex), unbounded `Promise.all(items.map(...))` opening thousands of concurrent sockets/queries (bound concurrency with `p-limit` / worker pools!). Profile with `node --cpu-prof --heap-prof`, `0x`, `clinic`, or `--trace-gc`.
- **Python**: GIL contention on CPU-bound Python loops inside `asyncio`/threaded servers (offload CPU/serialization work to C/Rust extensions, vectorized NumPy/Polars, or `ProcessPoolExecutor`), ORM object hydration overhead (`values_list`/`only`/streaming `iterator(chunk_size=...)`). Profile with `py-spy`, `cProfile`, `scalene`, or `tracemalloc`.
- **PHP / Ruby**: Per-request bootstrap/autoload overhead, N+1 ORM relations (Laravel `with()` / `preventLazyLoading()`, `lazyById()`/`chunkById()` instead of `Model::all()`), memory retention across long-lived workers (Laravel Octane / FrankenPHP / Swoole / Puma). Inspect query counts and memory peaks via `DB::getQueryLog()`, Clockwork/Telescope, or `rack-mini-profiler`.
- **Elixir / BEAM**: Single GenServer bottlenecking concurrent callers, large binary reference leaks across process heaps (use `:recon.bin_leak/1`), or copying large state into `Task.async_stream` messages.

### Browser, Mobile & Desktop UI (`Web`, `Flutter/Dart`, `Android`, `iOS`, `Electron/Tauri`)
- **Web Frontend**: Optimize Core Web Vitals—`LCP` (critical path waterfall, preload hero assets, SSR/streaming), `INP` (break up >50ms long tasks, debounce expensive handlers, move heavy compute to Web Workers), `CLS` (explicit media dimensions/aspect-ratio), bundle bloat (route/component lazy splitting, tree-shaking), and list virtualization for large collections. Avoid layout thrashing (interleaving `offsetHeight`/`getBoundingClientRect` reads with style writes).
- **Flutter & Dart**:
  - **Flutter UI**: Measure strictly in `--profile` mode using Flutter DevTools Performance & Memory tabs and `integration_test` `traceAction` timelines. Keep both **UI** and **Raster** threads within frame budget (`16.6ms` @ 60Hz, `8.3ms` @ 120Hz): use `ListView.builder`/`SliverList` (never `Column` over unbounded lists), scope widget rebuilds (`const` constructors, `ValueListenableBuilder` / `select`), isolate expensive `saveLayer`/backdrop-blur effects with `RepaintBoundary`, prefer `FadeTransition`/`AnimatedOpacity` over raw `Opacity` on animated subtrees, bound image decoding/memory (`cacheWidth`/`cacheHeight` and `PaintingBinding.instance.imageCache` limits), dispose `AnimationController`/`ScrollController`/`StreamSubscription`, offload JSON/crypto/image work via `Isolate.run`, and audit binary bloat with `flutter build --analyze-size`.
  - **Dart Standalone (CLI / Server / AOT)**: Benchmark compiled AOT (`dart compile exe`) separately from JIT (`dart run`); use `package:benchmark_harness` and `dart --observe` (DevTools CPU & allocation profiler); pass large binary buffers across isolates via `TransferableTypedData` to avoid deep-copy overhead.
- **Android Native (`ART`, `Kotlin`, `Compose`, `Views`)**:
  - **Build, Startup & Runtime (ART)**: Never benchmark `debuggable = true` builds (disables R8/AOT). Measure `release` or `<profileable android:shell="true" />` builds with **Baseline Profiles / Startup Profiles** and R8 full mode to minimize cold/warm startup (TTID/TTFD) and JIT jank.
  - **Main Thread, ANR & Coroutines**: Keep disk, Room/SQLite, JSON, and IPC off `Dispatchers.Main` (verify with `StrictMode` in debug); collect `Flow` with `repeatOnLifecycle` / `collectAsStateWithLifecycle`.
  - **UI, Memory & App Size**: In Compose, supply stable `key`s in `LazyColumn`/`LazyRow`, defer frequent state reads to layout/draw phases (`derivedStateOf`, lambda `Modifier.offset {}`), and verify Compose compiler stability/skippability reports (`@Immutable`/`@Stable`). In Views, run `DiffUtil` off the main thread and minimize overdraw. Detect `Activity`/`Context` leaks with `LeakCanary`, downsample bitmaps via Coil/Glide, and check APK/AAB size (R8, resource shrinking, ABI splits).
  - **Safe diagnostics**: Jetpack `Macrobenchmark` / `Microbenchmark`, `Perfetto` system traces, `adb shell dumpsys gfxinfo <pkg> framestats`, `adb shell dumpsys meminfo <pkg>`, `JankStats`, and `ApplicationExitInfo` (ANR/OOM/LMK forensics).
- **iOS & Hybrid Desktop (`Swift`/`Obj-C`, `Electron`/`Tauri`)**: iOS Instruments (`Time Profiler`, `Allocations`, `Core Animation` hitch rate); Electron/Tauri startup & IPC overhead (avoid serializing multi-MB payloads across WebView/IPC bridges on every frame).
