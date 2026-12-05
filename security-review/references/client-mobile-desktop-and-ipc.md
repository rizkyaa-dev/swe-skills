# Client, Mobile, Desktop, Browser, and IPC Reference

Apply this reference when the reviewed scope includes **Flutter/Dart, Android (Kotlin/Java), iOS/macOS (Swift/Objective-C), Browser Frontends (JS/TS/Wasm), Electron, Tauri, or Native Desktop applications (Windows/.NET/C++/Qt)**.

---

## 1. Fundamental Client-Side Principle

**Client-side controls are UX, not server trust boundaries.** Obfuscation, root/jailbreak detection, disabled UI buttons, client-side role checks, and hardcoded API keys inside mobile/desktop/browser bundles cannot protect server-owned assets or multi-tenant data. Conversely, client vulnerabilities **are real security findings** when untrusted network responses, deep links, files, IPC peers, or rendered content compromise the **user's device, local credentials, session, or host OS**.

---

## 2. Platform-Specific Attack Surfaces & Sinks

### Flutter & Dart (Mobile, Web, Desktop)
- **Local secret/token storage**: Storing OAuth/JWT refresh tokens, encryption keys, or PII in plaintext `SharedPreferences`, Hive (unencrypted box), SQLite, or local files instead of platform hardware-backed storage (`flutter_secure_storage` configured with Keychain/EncryptedSharedPreferences/Keystore).
- **TLS & networking**: Overriding `HttpClient.badCertificateCallback = (cert, host, port) => true` outside isolated local dev guards; logging `Authorization` headers or tokens in Dio/HTTP interceptors shipped in release builds.
- **Deep links & declarative routing**: Unvalidated `go_router` / `AppLinks` / platform deep-link parameters triggering privileged state mutations, open redirects, or loading attacker-chosen URLs inside authenticated WebViews (leaking session headers/cookies or JS bridges!).
- **WebView & Platform Channels**: `webview_flutter` / `flutter_inappwebview` registering `JavaScriptChannel` / `addJavaScriptHandler` without restricting loaded origins via navigation delegates; custom native plugins trusting untrusted arguments across `MethodChannel` without native-side bounds/path validation.
- **Verification.** Inspect `android/app/src/main/AndroidManifest.xml` and `ios/Runner/Info.plist` as local files. Apply R-SEC-08 to `flutter analyze`, the package lookup `dart pub outdated`, and the project test runner `flutter test`.

### Android (Kotlin / Java / Manifest)
- **Exported components (`AndroidManifest.xml`)**: `<activity>`, `<service>`, `<receiver>`, or `<provider>` with `android:exported="true"` (or implicit via `<intent-filter>`) lacking custom `signature`-level permissions or caller checks, allowing any co-installed app or browser `intent://` link to invoke internal flows.
- **Intent redirection & PendingIntents**: Extracting a nested `Intent` from untrusted `getParcelableExtra` and passing it to `startActivity`/`startService` (grants the attacker access to internal non-exported components and URI permissions!); creating `PendingIntent` with `FLAG_MUTABLE` and an implicit base `Intent`.
- **ContentProviders & file sharing**: `ContentProvider.openFile` / `query` allowing `..` path traversal or SQL injection; `FileProvider` `<root-path>` or overly broad `<files-path>` exposing app-internal databases/tokens via granted `FLAG_GRANT_READ_URI_PERMISSION`.
- **WebView**: `addJavascriptInterface` exposed to untrusted/HTTP origins, `setAllowFileAccessFromFileURLs(true)` / `setAllowUniversalAccessFromFileURLs(true)`, ignoring SSL errors in `onReceivedSslError` via `handler.proceed()`.
- **Network config**: `android:usesCleartextTraffic="true"` or debug `network_security_config.xml` trusting user CAs in production builds.

### iOS & macOS (Swift / Objective-C)
- **Custom URL schemes vs Universal Links**: Using unverified custom URL schemes (`myapp://oauth-callback`) for OAuth redirects without strict PKCE + state binding (any app can register the same custom scheme!) or accepting arbitrary actions/paths from `application(_:open:options:)`.
- **WebViews (`WKWebView`)**: `WKScriptMessageHandler` (`userContentController`) executing native actions without checking `message.frameInfo.isMainFrame` and `message.frameInfo.securityOrigin` against an allowlist.
- **Keychain & local data**: Keychain items stored with overly permissive accessibility (`kSecAttrAccessibleAlways`), sensitive fields left unmasked in background app-switcher snapshots, or sensitive values copied to general `UIPasteboard` without expiration/local-only options.
- **macOS IPC (XPC) & entitlements**: XPC services authenticating connecting clients by `processIdentifier` (PID is subject to PID reuse races!) instead of `auditToken` + code-signing requirement verification; Hardened Runtime weakened via `com.apple.security.cs.disable-library-validation` enabling dylib injection.

### Electron, Tauri & Native Desktop
- **Electron renderer-to-OS RCE chains**:
  - `nodeIntegration: true`, `contextIsolation: false`, or `sandbox: false` on any `BrowserWindow`/`WebContentsView` rendering remote or user-influenced content.
  - Preload scripts (`contextBridge.exposeInMainWorld`) exposing raw `ipcRenderer.send`/`invoke` channels instead of narrow, typed, argument-validated wrappers.
  - `ipcMain.handle` / `ipcMain.on` handlers failing to validate `event.senderFrame.url` origin.
  - `shell.openExternal(url)` called without strict `https:`/`mailto:` protocol allowlisting (`file:`, `smb:`, `ms-msdt:`, `search-ms:`, or custom OS URI handlers can execute local binaries or leak NTLM hashes!).
- **Tauri (v1 / v2)**: Overly broad capability/ACL scopes (`fs:allow-read`/`write` on `$HOME/**` or `**`, unrestricted `shell:allow-execute`), or custom Rust `#[tauri::command]` functions performing file/process/network operations on renderer-controlled strings without backend authorization/path confinement.
- **Native Desktop (Windows / macOS / Linux)**: Loading DLLs/shared libraries from current working directory, Downloads, or user-writable `PATH` entries (`LoadLibrary` without `LOAD_LIBRARY_SEARCH_SYSTEM32` / safe search flags); insecure auto-updater channels lacking cryptographic signature verification (TLS alone is insufficient if update metadata/mirrors are compromised); named pipes / local localhost HTTP servers accepting cross-origin browser requests (DNS rebinding / missing random auth token + CORS check!).

### Browser Frontend (React, Vue, Svelte, Vanilla, Wasm)
- **Context-mismatched DOM sinks**: `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, React `dangerouslySetInnerHTML`, Vue `v-html`, Svelte `{@html}`, Angular `bypassSecurityTrust*`, and URL attributes (`href`, `src`, `action`, `formAction`) accepting `javascript:` or `data:` schemes (note: React escapes text children, NOT `href={userUrl}` with `javascript:` in older versions or raw DOM assignments!).
- **Cross-window messaging**: `window.addEventListener("message", ...)` processing `event.data` without strict `event.origin` equality check; `postMessage(secret, "*")` broadcasting sensitive data to any framing/popup origin.
- **DOM clobbering & storage**: Reading security-critical config from clobberable `window`/`document` globals after injecting user HTML; storing long-lived privileged bearer tokens in `localStorage` on surfaces exposed to untrusted third-party scripts or rich-HTML rendering.
