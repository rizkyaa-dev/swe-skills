# Game Development, Real-Time Frame Pacing, and GPU Performance Reference

Read this reference when profiling or optimizing real-time game clients, engines, simulation loops, rendering pipelines, GPU/VRAM budgets, or sustained mobile/handheld thermal performance. For game backends, matchmaking, databases, and server observability, read [caching-databases-and-telemetry.md](caching-databases-and-telemetry.md) and [language-profilers-and-runtimes.md](language-profilers-and-runtimes.md).

---

## 1. Frame Pacing, Build Integrity & Bottleneck Triage

- **Never benchmark inside the Editor or Debug builds**: Engine editors (Unity/Unreal/Godot), debug symbols without optimization, graphics validation layers, and unstripped assertions distort CPU and GPU timings dramatically. Measure standalone `Profile`/`Development` or `Release` builds on target hardware using repeatable camera paths or deterministic replay seeds under matched resolution and VSync settings.
- **Measure frame time & low percentiles, not average FPS**: Report frame time in milliseconds (`16.6ms` @ 60Hz, `8.3ms` @ 120Hz, `33.3ms` @ 30Hz) alongside `p95`/`p99` frame times (or `1%` / `0.1%` low FPS) and hitch/spike counts. A 60 FPS mean with periodic `40ms` GC or shader-compile stalls still produces visible stutter.
- **Isolate the bottleneck stage before optimizing**:
  1. **Game / Simulation thread bound**: High main-thread CPU time (`Update`/`Tick`, physics, AI, animation, script glue) while the GPU has idle gaps.
  2. **Render / RHI thread bound**: High culling, draw-call submission, or command-buffer encoding cost on the render thread.
  3. **CPU-GPU sync stall**: `WaitForPresent`, pipeline flushes, synchronous GPU readbacks (`glReadPixels`, blocking staging-buffer maps), or dynamic buffer contention.
  4. **GPU bound**: Test by halving render resolution/scale—if frame time drops proportionally, the bottleneck is pixel/fragment shader, fill-rate, or memory bandwidth; if unchanged, inspect vertex/geometry count, compute passes, or CPU submission.

---

## 2. Game Loop, Real-Time Memory & Simulation Discipline

- **Zero-allocation steady-state frames**: Eliminate per-frame heap allocations inside `Update`, `FixedUpdate`, `Tick`, and render callbacks—reuse object pools (projectiles, particles, VFX, enemies, UI elements, scratch collections), prefer value types/`struct`/`Span`/`NativeArray`, cache component and shader property IDs, and avoid per-frame LINQ, boxing, capturing closures, or string concatenation/formatting.
- **Fixed-timestep & physics stability**: Clamp incoming `deltaTime` and cap physics substeps per frame to prevent the *physics spiral-of-death* after a hitch. Reduce dynamic collider overlaps with collision layer matrices, prefer primitive colliders over concave meshes, and use non-allocating batched physics queries (`RaycastNonAlloc`, broadphase queries).
- **Spatial partitioning & time-slicing**: Replace `O(N^2)` proximity, targeting, or AI checks with spatial hashes, quadtrees/octrees, or BVHs. Amortize heavy pathfinding, sightline, or AI planning across frames with explicit per-frame time budgets, and favor contiguous data-oriented layouts (ECS / Structure of Arrays) when updating large entity counts.

---

## 3. GPU, Rendering & Asset Streaming Pipeline

- **Draw calls & state-change reduction**: Batch static and dynamic geometry (GPU instancing, SRP Batcher/material instancing, sprite/texture atlases, merged static geometry) and minimize shader, material, and render-target state switches.
- **Shader / PSO compilation stutter**: Never trigger lazy shader or Pipeline State Object (PSO) compilation on first on-screen appearance—prewarm shader variant collections/PSO caches during loading screens and strip unused shader variants at build time.
- **Overdraw, fill-rate & post-processing**: Audit layered alpha-blended transparency (particles, foliage, full-screen UI); avoid unnecessary `discard`/alpha-test on mobile TBDR GPUs where it breaks early-Z; scale back expensive full-screen post-processing (SSAO, SSR, heavy bloom, DOF) on lower tiers; and bound real-time shadow cascades, shadow-map resolution, and dynamic light counts.
- **Geometry, culling & VRAM textures**: Apply mesh LODs, frustum culling, and occlusion culling. Compress textures for the target GPU (`ASTC` on modern Android/iOS, `ETC2` fallback, `BC7`/`BC1` on desktop/console) instead of shipping uncompressed RGBA32; enable mipmaps on 3D textures to prevent texture-cache thrashing, disable CPU Read/Write texture flags when unneeded, and track total VRAM/unified-memory budgets.
- **Async asset & level streaming**: Load and unload scenes, prefabs, meshes, and audio asynchronously (Addressables / background streaming loaders) with bounded per-frame instantiation and upload budgets—never trigger synchronous disk I/O or bulk texture uploads mid-gameplay.

---

## 4. Mobile & Handheld Sustained Thermal Performance

- **Benchmark sustained runs, not minute one**: Execute continuous representative gameplay loops for `5`–`15` minutes on target mobile/handheld hardware to expose CPU/GPU **thermal throttling** and battery draw—a 60 FPS cold burst that throttles to 25 FPS after 4 minutes fails in production.
- **Respect tile-based GPU (TBDR) architectures**: On Adreno, Mali, and Apple mobile GPUs, avoid unnecessary render-target load/store/resolve passes, keep memory bandwidth minimal, use `mediump`/FP16 precision in fragment shaders where visually equivalent, and support dynamic resolution scaling or explicit frame-rate caps (`30`/`60` FPS) to preserve thermal headroom.

---

## 5. Engine & GPU Profiling Tooling

- **GPU & Frame Capture**: `RenderDoc` (cross-platform draw-call, render-pass, overdraw, and shader inspection), `NVIDIA Nsight Graphics`, `AMD Radeon GPU Profiler (RGP)`, `Android GPU Inspector (AGI)` / `Arm Streamline` / `Qualcomm Snapdragon Profiler`, and Apple `Metal System Trace` / Xcode GPU Frame Capture.
- **Cross-Engine CPU & Frame Timeline**: `Tracy` (nanosecond frame/zone/lock/memory profiler for `C`/`C++`/`Rust`/custom engines), `Perfetto` (Android CPU + GPU counters), `Optick` / `Superluminal`.
- **Unity**: Unity Profiler in standalone Development builds with targeted `ProfilerMarker` scopes (avoid leaving Deep Profile on for timing comparisons), Memory Profiler (managed vs native heap & asset duplication), Frame Debugger, `IL2CPP` + `Burst`/`Jobs` for hot loops, SRP Batcher compatibility checks, and incremental GC / zero-GC frame audits.
- **Unreal Engine**: `Unreal Insights` (CPU, Trace, Memory, Asset Loading), runtime commands (`stat unit`, `stat gpu`, `stat rhi`, `stat scenerendering`, `ProfileGPU`), Lumen/Nanite/Virtual Shadow Map budgets, and PSO precaching validation.
- **Godot**: Godot Profiler & Visual Profiler, Monitors (draw calls, primitives, video RAM, orphan nodes), `MultiMesh`/batching, and selecting the appropriate renderer (`Forward+` vs `Mobile` vs `Compatibility`).
- **WebGL / WebGPU & Flutter Flame**: Browser DevTools Performance + GPU timelines, `Spector.js` (WebGL frame capture), GPU timestamp queries (`EXT_disjoint_timer_query` / WebGPU timestamp queries), sprite/atlas batching (`Canvas.drawAtlas` / `SpriteBatch` in Flame), and Flutter `--profile` DevTools UI/Raster thread budgets.
- **Custom `C++` / `Rust` Engines (`wgpu`, `Vulkan`, `DX12`, `Metal`, `Bevy`, `SDL`)**: Profile in `--release` with debug info (`-O2 -g` / `debug = true`), instrument frame zones with `Tracy`, inspect GPU passes with `RenderDoc`, and verify ECS archetype locality and command-buffer parallelism.
