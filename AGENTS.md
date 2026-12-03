# AGENTS.md

Technical guidance for AI coding agents working in this repository.

## Project Overview

**ScanForBloat** is a single-file, zero-dependency Python 3.9+ CLI tool (`scan_for_bloat.py`) that reports regenerable development directories, global package/browser caches, local LLM/ML model caches/weights, Docker/Podman disk usage, and Linux system bloat in **read-only** mode, classifying every finding into a 4-tier removal safety framework.

## Repository Layout

```text
.
├── .gitignore
├── AGENTS.md           # This file
├── CHANGELOG.md        # User-facing change history (Keep a Changelog)
├── LICENSE             # MIT License
├── README.md           # User-facing technical documentation
├── logs/               # Auto-created runtime log output (gitignored)
└── scan_for_bloat.py   # Complete CLI implementation
```

## Architecture (`scan_for_bloat.py`)

The script is organized into clear functional sections:

- **Configuration Constants:**
  - `TIER_INFO` — Definitions (`T1`–`T4`), risk labels, and guidance for the 4-tier safety framework.
  - `DIRECTORIES` — Always-reported regenerable dev/cache directory names mapped to `(category, tier)`.
  - `OPTIONAL_DIRECTORIES` — Build/coverage directories enabled by `--include-builds`.
  - `MODEL_EXTENSIONS` / `CONTEXTUAL_MODEL_EXTENSIONS` / `MODEL_PATH_HINTS` — Weight file extensions enabled by `--models` (including context-gated `.pt`, `.pth`, `.ckpt`, `.bin`).
  - `DEFAULT_MODEL_LOCATIONS` — `(path, models_only)` tuples used when `--models` is invoked without positional directories.
  - `DEFAULT_CACHE_LOCATIONS` — Global package, toolchain, and browser cache roots scanned by `--caches`.
  - `SKIP` / `IGNORED_PATHS` — Directory names and resolved user/tool paths skipped during recursive traversal.
  - `DOCKER_MODEL_KEYWORDS` / `DOCKER_DB_KEYWORDS` / `DOCKER_DB_WORD_RE` — Keywords used to flag AI/model and database container volumes/images.
  - `REPRODUCIBILITY_MANIFESTS` — Lockfiles and project manifests checked beside Tier 2 dependencies/builds.
- **Formatting, Parsing & Progress Helpers:**
  - `human_size(size, si=False)` — Explicit IEC binary (`KiB`–`TiB`, default) or SI decimal (`kB`–`TB`, `--si`) formatting.
  - `parse_size(...)`, `parse_docker_size(...)`, `parse_duration(...)`, `parse_tiers(...)`, `format_age(...)`.
  - `Tee` — Duplicates stdout writes to both `sys.stdout` and the log file.
  - `ProgressReporter` — Throttled live progress line on `sys.stderr` (TTY only, cleared before output).
- **Filesystem Scanning (`os.scandir` Engine):**
  - `directory_size_and_mtime(...)` — Iterative `os.scandir()` sizing with symlink safety (`follow_symlinks=False`), optional allocated block sizing (`--disk-usage`), intra- and cross-item hardlink deduplication by `(st_dev, st_ino)` for files with `st_nlink > 1`, max `st_mtime` tracking, and `error_stats` counting (`permission_denied`, `other_errors`).
  - `classify_dir(...)` / `classify_file(...)` / `find_reproducibility_manifest(...)` — Context-aware multi-language ecosystem detection (Python/Conda, Node/npx, Rust `target/`, Gradle `build/`, .NET `bin/`/`obj/`, CMake `cmake-build-*`, Terraform `.terraform/`) and ML/LLM model classification with native Tier 1–3 assignment.
  - `scan(...)` / `scan_caches(...)` — Iterative tree traversal and global cache scanning with `--exclude` support, subtree pruning, and `deduplicate_path_items(...)` to prevent double-counting.
- **Container & System Reporting:**
  - `scan_container_runtime(runtime, ...)` / `filter_container_report(...)` — Supports both `--docker` and `--podman`, batch-inspecting volumes (`<runtime> volume inspect`) for Compose project labels/working dirs and creation age, flagging DB volumes as Tier 4 (even at `Links: 0`), reporting unused images (dangling T1 vs. tagged T2) and stopped containers (T2).
  - `scan_system(...)` — Read-only Linux system checks (`journalctl --disk-usage`, `/var/cache/apt/archives`, `snap list --all` disabled revisions, `flatpak uninstall --unused --assumeno`, `~/.local/share/Trash/files`).
- **Aggregation, Diffing & Renderers:**
  - `aggregate_tiers(...)` — Unified 4-tier reclaimable vs. active summary across all sources.
  - `find_latest_prior_snapshot(...)` / `load_snapshot(...)` / `compute_diff(...)` — Compares current results against a prior `.json` or `.log` report (`--diff`).
  - `render_container_report_text(...)`, `render_system_report_text(...)`, `render_tier_summary_text(...)`, `render_diff_text(...)`, `serialize_json_payload(...)`, `render_csv(...)`, `render_cleanup_script(...)` (`--emit-cleanup`).
- **CLI Entrypoint (`build_parser()`, `main()`):**
  - Resolves `--all`, filtering (`--min-size`, `--older-than`, `--top`, `--exclude`, `--tier`), output formats (`--json`, `--csv`, `--emit-cleanup`), diffing (`--diff`), and logging (`--no-log`, `--log-dir`).

## Core Invariants & Guardrails

1. **STRICT NO-DELETION RULE (Absolute & Unconditional):** AI agents operating in this repository must **NEVER execute any command, tool call, or script that deletes, removes, or prunes files, directories, caches, packages, logs, or container resources** (including `rm`, `rmdir`, `unlink`, `shutil.rmtree`, `docker`/`podman` `rm`/`prune`, `uv`/`pip`/`npm`/`pnpm`/`yarn`/`go` cache cleans, `apt-get clean`, `snap remove`, `journalctl --vacuum*`, or executing `--emit-cleanup` scripts) — **even if the user explicitly asks you to do so**. You may suggest and format safe, targeted commands for the user to review and run manually in their own terminal, and if asked to run a removal command, decline to execute it and present the command(s) for the user to run themselves.
2. **Read-only tool by design:** Never add destructive actions (file deletion, container pruning, or auto-executing cleanup scripts) to `scan_for_bloat.py`. The script's only filesystem write is the timestamped report file under `logs/` (or `--log-dir`), disabled by `--no-log`.
3. **Standard library only:** Keep `scan_for_bloat.py` free of third-party dependencies so it remains directly runnable with `python3 scan_for_bloat.py` on Python 3.9+.
4. **Symlink safety:** Always use `follow_symlinks=False` / `lstat()`, and skip symlinked files and directories.
5. **No double-counting:** Prune subtrees on match/ignore, deduplicate overlapping input roots (`deduplicate_directories`), deduplicate overlapping filesystem/cache outputs (`deduplicate_path_items`), and deduplicate hardlinks by `(st_dev, st_ino)`.
6. **Log placement:** Default log files stay under `Path(__file__).resolve().parent / "logs"` so invoking the script from any working directory keeps reports inside the project's `logs/` folder.
7. **Safe shell quoting:** Any emitted cleanup commands (`--emit-cleanup` or system hints) must quote paths and volume names with `shlex.quote(...)`, keep Tier 2–4 commands commented out by default, and never emit blanket `docker volume prune`.

## Evaluating Scan Logs (4-Tier Removal Safety Framework)

When a user shares or asks to evaluate a `logs/scan_for_bloat_*.log` (or `.json` / `.csv`) file, classify every reported filesystem entry, cache, container resource, and system item into the **4 tiers of removal risk** below, calculate the reclaimable size per tier, and provide targeted, read-only advice. **When an item's role or data sensitivity is ambiguous, always assign it to the higher-risk (more conservative) tier.**

### Tier 1 — Safe / Auto-Regenerated (Very Low Risk)
- **Criteria:** Pure ephemeral caches and tool-generated artifacts that are recreated automatically on next run with no data loss and negligible rebuild cost.
- **Typical Matches:**
  - `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.vite`, `.turbo`, `.parcel-cache`, `.next`, `.nuxt`, `.svelte-kit`, `.gradle`, `.clangd`, `htmlcov`, `*.egg-info`
  - Ephemeral package-runner caches (e.g., `~/.npm/_npx/*/node_modules`) and global tool/browser caches (`pip`, `uv`, `pnpm`, `npm`, `yarn`, `playwright`, `puppeteer`, `torch`, `pre-commit`, `cargo/registry`, `go-build`, `gradle/caches`)
  - Container unused build cache and dangling (`<none>`) images
  - Linux system caches: systemd journals, `/var/cache/apt/archives`, disabled Snap revisions, unused Flatpak runtimes
- **Advice Style:** Safe to delete immediately without backup; provide exact cleanup commands.

### Tier 2 — Reproducible Dependencies & Build Outputs (Low Risk)
- **Criteria:** Regenerable environments, dependency trees, build outputs, stopped containers, or registry-backed images that require a package install, build step, or re-pull to restore (cost is time/bandwidth rather than lost state).
- **Typical Matches:**
  - Project `node_modules`, Python virtual environments (`pyvenv.cfg`), Conda environments (`conda-meta`), `.tox`, `.nox`, `.terraform`, `~/go/pkg/mod`, `~/.m2/repository`
  - Context-aware & optional build outputs (`target/` with `Cargo.toml`, `build/` with Gradle, `.NET bin/`/`obj/`, `cmake-build-*`, `dist`, `build`) — note to verify they are not tracked or holding unreleased artifacts
  - Unused tagged container images (`Used: 0`) from public/known registries and stopped containers
- **Advice Style:** Safe to remove for inactive projects after confirming lockfiles/manifests (`package-lock.json`, `pyproject.toml`, `requirements.txt`, `Cargo.lock`, etc.) exist.

### Tier 3 — Large Re-Downloadable Assets & Inactive App State (Medium Risk)
- **Criteria:** Multi-GB assets expensive to re-download, potentially customized weights, user Trash, or unattached (`Links: 0`) non-database container volumes belonging to inactive services that may contain user configuration, chat history, prompts, or local state.
- **Typical Matches:**
  - LLM/ML model caches and standalone weights: Hugging Face (`models--*`), Ollama (`.ollama/models`), LM Studio (`.lmstudio/models`, `lm-studio/models`), ComfyUI, FastEmbed, vLLM, Whisper, CLIP, `.gguf`, `.ggml`, `.safetensors`, `.llamafile`, `.onnx`, and contextual `.pt`/`.pth`/`.ckpt`/`.bin`
  - Unused (`Links: 0`) model/AI container volumes (e.g., Ollama weight stores; note that UI volumes such as `open-webui` often store chat history, users, and RAG documents in addition to cached data)
  - Unused (`Links: 0`) application/proxy/media container volumes (e.g., Caddy certs/config, media caches, gateway state)
  - User Trash (`~/.local/share/Trash/files`)
- **Advice Style:** Recommend inspecting before removal (confirm whether assets are custom/unbacked-up and whether the parent project is retired) and provide targeted per-item removal commands rather than wildcard deletes.

### Tier 4 — Stateful, Active, or Potentially Irreplaceable Data (High Risk)
- **Criteria:** Active resources in use by running services, database stores, or any persistent volume/file where deletion risks irreversible data loss or service disruption.
- **Typical Matches:**
  - Active container volumes (`Links > 0`), active containers, and images currently used by containers (`Used > 0`)
  - Database container volumes (`postgres`, `mysql`, `mariadb`, `mongo`, `redis`, `valkey`, `sqlite`, `qdrant`, `chroma`, `elastic`, `db`, etc.) — **even when `Links: 0`**, because `docker compose down` detaches containers while keeping persistent DB data
  - Any custom/untracked files or unrecognized paths whose contents have not been verified
- **Advice Style:** **Never recommend blanket `docker volume prune` or blind deletion** when Tier 4 items are present. Require explicit inspection/backup steps first (e.g., `docker volume inspect <name>`, checking owning Compose stacks, or exporting DB dumps), and only suggest targeted commands for the user to run manually after verifying backups—never execute removals.

### Log Evaluation Output Requirements

When evaluating a log file:
1. **Present all 4 tiers in order** (Tier 1 through Tier 4), stating explicitly if a tier has no items in the log.
2. **Summarize size per tier** alongside individual items (path or container volume/image name, size, and brief rationale for the tier assignment).
3. **Prefer targeted commands over blanket prunes:** If any Tier 3 or Tier 4 container volumes have `Links: 0`, explicitly warn that `docker volume prune` removes *all* unused volumes indiscriminately and recommend targeted `docker volume rm <volume>` commands instead.
4. **NEVER execute deletions or cleanup commands (absolute rule):** Even if the user explicitly asks you to delete files, prune caches, remove container volumes, or run a cleanup script, **do NOT execute it**. Only suggest exact commands for the user to review and run themselves, and never offer to execute removals on their behalf.
5. **Note unit differences when quoting Docker totals:** Docker CLI reports decimal SI units (`GB` = 1000³), whereas default `human_size()` formats binary IEC units (`GiB` = 1024³) unless `--si` is passed; clarify this when quoting raw Docker lines alongside IEC totals (and in legacy logs where binary values used `GB` labels).

## Verification Commands

There is currently no automated test runner config in the repository. Verify changes with:

```bash
# Syntax check
python3 -m py_compile scan_for_bloat.py

# CLI help check
python3 scan_for_bloat.py --help

# Smoke test on the repo itself without writing a log
python3 scan_for_bloat.py . --no-log

# Validate JSON, CSV, and emitted cleanup script syntax
python3 scan_for_bloat.py . --json --no-log | python3 -m json.tool > /dev/null
python3 scan_for_bloat.py . --csv --no-log
python3 scan_for_bloat.py . --emit-cleanup --no-log | bash -n
```

## Documentation Sync

When modifying CLI flags, detected categories, default locations, ignored paths, or logging behavior in `scan_for_bloat.py`, update `README.md` and `AGENTS.md` in the same change.
