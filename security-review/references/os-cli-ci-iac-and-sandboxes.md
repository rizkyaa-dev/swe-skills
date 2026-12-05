# OS Processes, CLI, Filesystems, CI/CD, IaC, and Deterministic Sandboxes Reference

Apply this reference when the reviewed scope invokes **OS commands/CLIs, manipulates filesystem paths/archives, runs Shell/PowerShell scripts, defines Containers/Kubernetes/Terraform/Cloud IAM, configures CI/CD pipelines, or implements Smart Contracts / Deterministic VMs**.

---

## 1. OS Process & CLI Argument Injection (All Languages)

- **Shell-free array exec is NOT immune to flag injection**: Calling `execve`, `Command::new("git").args(["clone", user_input])`, `subprocess.run(["tar", ...])`, `Process.run`, or `child_process.execFile` avoids `/bin/sh` metacharacters (`; | && $()`), **but user strings starting with `-` or `--` are parsed as flags by the target binary!**
  - Classic RCE/file-read vectors via flags: `git` (`--upload-pack=...`, `-c core.sshCommand=...`), `ssh`/`scp` (`-oProxyCommand=...`), `tar` (`--checkpoint-action=exec=...`), `find` (`-exec`), `curl` (`-o`, `-K`, `@file`), `rg`/`grep`/`awk`, compilers, and language runtimes.
  - **Required defense**: Validate input schema AND place `--` (end-of-options) before positional operands when the target CLI honors POSIX `--`, OR reject leading `-` explicitly (`!arg.startsWith("-")`).
- **Windows process creation pitfalls (`CreateProcess` / `cmd.exe`)**:
  - On Windows, arguments passed as an array in Python/Node/Rust/Go/.NET are serialized back into a single command-line string decoded by the child's CRT (`CommandLineToArgvW`)—EXCEPT `.bat` and `.cmd` targets (including `npm.cmd`, `npx.cmd`, `mvnw.cmd`), which invoke `cmd.exe` with completely different `%VAR%`, `^`, `&`, `|`, `"` parsing rules! Never pass untrusted arguments to `.bat`/`.cmd` wrappers or `shell: true` on Windows (CVE-2024-24576 class).
- **Environment & search-path inheritance**: Spawning child processes with attacker-influenced environment variables (`LD_PRELOAD`, `DYLD_INSERT_LIBRARIES`, `PYTHONPATH`, `NODE_OPTIONS`, `RUBYOPT`, `PERL5OPT`, `GIT_SSH_COMMAND`, `PATH`, `HOME`) or resolving executables relative to an untrusted working directory.

---

## 2. Cross-Platform Filesystem & Archive Hazards

- **Lexical vs physical path containment**:
  - Verify containment during the filesystem operation, including every intermediate directory that other users can change. On Linux, `O_NOFOLLOW` on a single open checks only the final component. For a tree with mutable ancestors below the trusted root, look for root-relative resolution such as `openat2` with `RESOLVE_BENEATH` or a root-scoped API such as Go's `os.Root`. Check mount restrictions separately if mounts are part of the threat model.
- **Windows-specific path traps**:
  - **UNC & WebDAV coercion**: Allowing paths like `\\attacker.tld\share\file` or `\\?\UNC\...` causes Windows `CreateFile`/filesystem APIs to initiate outbound SMB/WebDAV connections, leaking NTLM hashes or relaying credentials!
  - **Drive-relative & rooted paths**: `C:foo` resolves relative to the per-drive current directory, not `C:\foo`; `\foo` resolves to the current drive root; NTFS Alternate Data Streams (`upload.png::$DATA` or `file.php:$INDEX_ALLOCATION`) and trailing dots/spaces (`shell.php.` normalized to `shell.php` by Win32!) bypass naive extension checks.
  - **Case-insensitivity & Unicode normalization**: Checking blocklists case-sensitively (`!= ".git"`) on Windows/macOS APFS allows `.GIT` or `git~1` 8.3 short-name bypasses (famous Git `.git/config` RCE pattern!).
- **Archive extraction (`ZipSlip`, Symlink chains, Bombs)**:
  - Check every entry's normalized destination path **and** entry type (reject or defer/validate symlink and hardlink entries pointing outside the extraction root!), enforce uncompressed byte and file-count budgets (zip/gzip/zstd/XML/YAML decompression bombs), and set restrictive file permissions instead of blindly applying archive-supplied `chmod`/setuid bits.

---

## 3. Shell (`sh`/`bash`) & PowerShell Scripts

- **POSIX / Bash**: Unquoted `$var` undergoing word-splitting and glob expansion; `eval`; Bash arithmetic contexts `(( user_var == 1 ))`, `[[ $user_var -eq 1 ]]`, or associative array subscripts executing arbitrary `$(cmd)` expressions!; `mktemp` omitted in `/tmp` enabling symlink/prediction races.
- **PowerShell**: `Invoke-Expression` (`iex`), building `pwsh -Command "... $untrusted ..."` via string interpolation instead of passing arguments or environment variables read as data (`$env:INPUT_VAL`), execution of untrusted `.ps1` scripts or unconstrained `ConvertFrom-Json`/type deserialization in legacy pipelines.

---

## 4. CI/CD Pipelines (GitHub Actions, GitLab CI, Build Systems)

- **Untrusted code execution with privileged context**: GitHub Actions `pull_request_target` or `workflow_run` checking out the untrusted fork commit (`actions/checkout` with `ref: ${{ github.event.pull_request.head.sha }}`) and running `npm install`, `cargo test`, `make`, linters, or build scripts—immediately granting fork attackers write `GITHUB_TOKEN` and repository secrets!
- **Template expression injection**: Interpolating `${{ github.event.issue.title }}`, PR body, branch name, or commit message directly inside a `run:` shell script instead of binding it to an intermediate `env:` variable (`TITLE: ${{ ... }}` then `"$TITLE"`).
- **Permissions & supply chain**: Missing top-level `permissions: contents: read` least-privilege default; third-party actions pinned to mutable tags (`@v3`, `@main`) rather than full 40-char commit SHAs; artifact upload/download poisoning across untrusted workflow stages; cache poisoning across privilege levels.

---

## 5. Containers, Kubernetes, and Infrastructure-as-Code (IaC)

- **Container & K8s**: `privileged: true`, mounting `/var/run/docker.sock` or sensitive `hostPath` (`/`, `/etc`, `/proc`), `hostNetwork`/`hostPID`, running as `UID 0` without `allowPrivilegeEscalation: false` / dropped capabilities, missing egress/ingress `NetworkPolicy`, secrets baked into `Dockerfile` `ENV`/`ARG` layers or build history.
- **Cloud IAM & Terraform**: Wildcard `Action: "*"` or `Resource: "*"` combined with privilege-escalation primitives (`iam:PassRole`, `sts:AssumeRole`, `lambda:UpdateFunctionCode`), public object-storage ACLs/policies, unauthenticated database/cache/admin security groups (`0.0.0.0/0`, `::/0`), plaintext secrets stored in unencrypted Terraform state or committed `.tfvars`.

---

## 6. Deterministic VMs & Smart Contracts (Solidity/EVM, Rust/Solana/CosmWasm, Move)

- **State & reentrancy**: External calls, token transfers (ERC-777/ERC-721 hooks, native ETH `.call`), or CPI invocations executed **before** updating internal balances/nonces (violating Checks-Effects-Interactions without reentrancy guards), including **read-only reentrancy** across shared view functions!
- **Account & authority validation**: Solana/Anchor instructions missing `Signer<'info>`, owner/program ID checks, PDA canonical bump seeds, or account-confusion/duplicate-mutable-account checks; EVM `tx.origin` used for authorization, unprotected `initialize()` on upgradeable proxies, `delegatecall` storage-slot collisions or arbitrary target addresses.
- **Economic & deterministic math**: Rounding/truncation direction favoring user in deposit/mint/withdraw share math (ERC-4626 first-depositor inflation attack!), spot AMM reserve reads vulnerable to single-block flash-loan manipulation, missing slippage/deadline parameters, cross-chain or cross-contract signature replay (missing `chainId`, contract address, or nonce in EIP-712 digest), unbounded array loops causing permanent gas-limit DoS on withdrawals/liquidations.
