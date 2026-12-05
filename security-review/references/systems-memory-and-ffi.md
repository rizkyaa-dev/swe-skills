# Systems, Native Code, Memory Safety, and FFI Reference

Apply this reference when the reviewed scope includes **C, C++, Rust (`unsafe` or FFI), Zig, Assembly, WebAssembly (Wasm)**, or native interop bridges (**Go `cgo`, JVM JNI, Python `ctypes`/`cffi`/Cython/CPython C-API, Dart `dart:ffi`, Node N-API/native addons, .NET P/Invoke/`unsafe`**).

---

## 1. High-Risk Vulnerability Patterns & Sinks

### Allocation, Arithmetic, and Bounds
- **Allocation size overflow**: `malloc(count * elem_size)` or `len + header_size` wrapping around before allocation, followed by an unbounded copy into an undersized buffer. Require checked multiplication/addition (`__builtin_mul_overflow`, `checked_mul`, `calloc`, or explicit `SIZE_MAX / elem_size` bounds).
- **Signedness and integer truncation**: Negative `int` / `ssize_t` passing an `< max_len` check and converting to a huge unsigned `size_t` in `memcpy`, `read`, `strncpy`, or slice construction; 64-bit lengths truncated into `uint32_t` / `uint16_t` headers.
- **Off-by-one and NUL-termination**: `strncpy`, `snprintf` return values (returns would-be length, not bytes written!), `readlink`, or fixed-width protocol fields read by `strlen`/`strcpy` without guaranteed trailing `\0`.
- **Format-string control**: Non-constant format strings in `printf`/`syslog`/`snprintf` families where attacker input reaches format specifiers (`%n`, `%s`, `%x`).

### Lifetimes, Ownership, and Undefined Behavior (UB)
- **Use-after-free (UAF) and double-free**: Error-cleanup `goto` paths freeing a pointer without nulling or transferring ownership; C++ `std::string_view`, `std::span`, reference, or iterator retained across container reallocation or temporary destruction; async callbacks/threads outliving stack or arena-allocated state.
- **Uninitialized memory disclosure**: Struct padding bytes or partially initialized stack/heap buffers copied across network, IPC, kernel/user, or FFI boundaries (`memset` or full initialization required before serialization).
- **C++ object safety**: Missing virtual destructors on polymorphic bases, slicing, exception throwing across `noexcept`/`extern "C"` boundaries, data races on non-atomic `std::shared_ptr` instances (control block is atomic; the `shared_ptr` variable itself is not).

### Rust `unsafe` and Soundness Boundaries
- **Safe wrapper unsoundness**: Public safe Rust functions calling `unsafe` internally without enforcing every precondition on arbitrary caller inputs.
- **Slice/string construction**: `slice::from_raw_parts(ptr, len)` with null/unaligned `ptr` (even when `len == 0`!), out-of-bounds `len`, uninitialized bytes, or mutable aliasing (`&mut` coexisting with any other live reference); `str::from_utf8_unchecked` on unvalidated external bytes.
- **`Send`/`Sync` & `transmute`**: Manual `unsafe impl Send/Sync` on types holding raw pointers/handles without thread-safety guarantees; `mem::transmute` altering layout, validity invariants (e.g., invalid enum discriminant or `bool` not `0`/`1`), or lifetimes.
- **Unwinding across FFI**: Panics escaping `extern "C"` functions without `catch_unwind` or `"C-unwind"` ABI.

### Cross-Language FFI Bridges (`cgo`, JNI, `ctypes`, `dart:ffi`, N-API, P/Invoke)
- **Managed pointers and asynchronous native work.** Verify who owns the data and how long its address stays valid. In JNI, `NewGlobalRef` keeps the object reachable while the collector may move it. Keep `GetPrimitiveArrayCritical` access short, observe its blocking restrictions, and release it before handing work to an async consumer. A native-owned copy with a defined release point is one option. For Go, .NET, and Dart, check the runtime's pinning, callback, and allocation lifetime rules through completion.
- **Ownership & allocator mismatch**: Freeing memory with `free()` when it was allocated by Rust's allocator, `CoTaskMemAlloc`, C++ `new[]`, or a different CRT heap on Windows.
- **String encoding & interior NULs**: Passing UTF-8/UTF-16 strings containing embedded `\0` (`"safe\0../../etc"`) from a length-delimited managed string (Rust/Go/Python/Dart/JS) into a NUL-terminated C API, causing truncation between validation and OS execution.

### WebAssembly (Wasm) & Host Sandboxes
- **Host-import capability overreach**: Exposing unrestricted WASI filesystem/network/env capabilities or custom host functions to untrusted Wasm modules.
- **Guest pointer validation**: Host functions reading `(guest_offset, guest_len)` from linear memory without checked `offset + len <= memory.size()` bounds or re-validating pointers after calling back into guest exports that may trigger `memory.grow` (invalidating host memory views/slices!).

---

## 2. False-Positive Traps to Avoid

- **Rust `unsafe` keyword alone**: Do not report an `unsafe` block as a vulnerability unless you identify a broken invariant reachable by safe callers or untrusted input. Document verified invariants as `MITIGATED`.
- **Copy bounds.** For `memcpy`, prove the byte count fits the readable source and writable destination from the actual offsets. For `strcpy`, prove a terminator exists within the readable source and the destination has room for all bytes through that terminator. Both operations require nonoverlapping copied regions. Compare the bounds even when the sizes are constants.
- **Intentional wrapping hashes/crypto**: Explicit `wrapping_add` in non-allocation hash/PRNG math is not an integer-overflow bug unless the result drives bounds, privilege, or financial accounting.

---

## 3. Ecosystem Files and Verification Tools

Inspect manifests and build flags (`CMakeLists.txt`, `Makefile`, `Cargo.toml`, `Cargo.lock`, `build.zig`, `.bazelrc`) for compiler hardening (`-fstack-protector-strong`, `-D_FORTIFY_SOURCE=2`, `-Wl,-z,relro,-z,now`, `-fPIE`, `/GS`, `/DYNAMICBASE`, `/CETCOMPAT`, Rust `overflow-checks = true`).

Apply R-SEC-08 before using these tools. Cargo builds and checks can execute a package's `build.rs`, and test harnesses execute project code.
- **Rust**: `cargo audit`, `cargo clippy`, `cargo test`, `cargo +nightly miri test` (for unsafe/UB invariants).
- **C / C++**: Run unit/fuzz harnesses compiled with `-fsanitize=address,undefined` (`ASAN`/`UBSAN`) or `-fsanitize=thread` (`TSAN`).
- **Go (`cgo`).** With cgo enabled on a supported platform, `go test -race ./...` checks for data races during tests. For the stricter cgo pointer checks on Go 1.21 and later, set `GOEXPERIMENT=cgocheck2` in the build environment before compiling or running `go test`.
