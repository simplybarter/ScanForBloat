# ScanForBloat

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![Platform: Linux | macOS](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-lightgrey.svg)](#requirements)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Mode: Read-Only](https://img.shields.io/badge/mode-read--only-brightgreen.svg)](#features)

A read-only Python CLI utility that scans directories, global package/browser caches, LLM/ML model stores, Docker/Podman resources, and Linux system caches—classifying every finding into a 4-tier removal safety framework and saving timestamped reports.

## Features

- **Strictly read-only:** Never deletes, moves, or modifies scanned files or container resources.
- **Zero external dependencies:** Uses only the Python standard library (plus optional system CLIs like `docker`, `podman`, `journalctl`, `snap`, or `flatpak` when requested).
- **Fast & accurate sizing:** Iterative `os.scandir()` traversal, symlink safety, intra- and cross-directory hardlink deduplication by `(st_dev, st_ino)`, optional allocated-block measurement (`--disk-usage`), explicit IEC (`KiB`/`MiB`/`GiB`) vs. SI (`--si`) units, and unreadable/permission-denied path counts.
- **Built-in 4-Tier Removal Safety Framework:** Tags every item `T1`–`T4`, detects lockfiles/manifests for Tier 2 reproducibility, identifies database container volumes as Tier 4 even when `Links: 0`, and attaches Docker Compose project metadata via `volume inspect`.
- **Flexible filtering, diffing & export:** Filter by `--min-size`, `--older-than`, `--top`, `--exclude`, and `--tier`; diff against prior scans (`--diff`); and export as text, `--json`, `--csv`, or a reviewable bash script (`--emit-cleanup`).
- **Automatic logging:** Mirrors every report to stdout and `logs/scan_for_bloat_<YYYYMMDD_HHMMSS>.<log|json|csv|sh>` (unless `--no-log` is passed).

## Requirements

- **Python 3.9+** (uses `pathlib.Path.is_relative_to`)
- **Platform:** Full support on **Linux** (Ubuntu/Debian gets full `--system` coverage including APT & Snap; other systemd/XDG distros skip unavailable tools cleanly). Core scans, `--models`, and `--docker`/`--podman` also work on **macOS** (global `--caches` targets `~/.cache`, not `~/Library/Caches`; `--system` is Linux-only).
- **Optional CLIs:** `docker` (`--docker`), `podman` (`--podman`), `journalctl` / `snap` / `flatpak` (`--system`)

## Repository Structure

```text
.
├── .gitignore
├── AGENTS.md           # Technical reference, invariants, and 4-tier log evaluation guide
├── CHANGELOG.md        # User-facing change history (Keep a Changelog)
├── LICENSE             # MIT License
├── README.md           # Project overview and usage guide
├── logs/               # Auto-created directory for timestamped scan reports (gitignored)
└── scan_for_bloat.py   # Standalone CLI entrypoint
```

## Usage

```bash
python3 scan_for_bloat.py [options] [directories ...]
```

### Common Examples

```bash
# Scan the current directory for regenerable dev bloat
python3 scan_for_bloat.py

# Scan projects, hiding anything under 10 MB or modified within the last 30 days
python3 scan_for_bloat.py --min-size 10MB --older-than 30d ~/projects

# Scan global package, toolchain, and browser caches (uv, pip, npm, pnpm, go, cargo, playwright...)
python3 scan_for_bloat.py --caches --min-size 10MB

# Scan common default locations for LLM/ML models and caches
python3 scan_for_bloat.py --models

# Report Docker disk usage (with Compose labels, DB volume tagging, unused images & stopped containers)
python3 scan_for_bloat.py --docker --all-volumes

# Report Linux system bloat (systemd journals, apt cache, disabled snaps, flatpak, user trash)
python3 scan_for_bloat.py --system

# Full audit across dev builds, models, global caches, containers, and system bloat
python3 scan_for_bloat.py --all --min-size 10MB

# Compare current Docker/filesystem state against the latest previous log
python3 scan_for_bloat.py --docker --diff

# Emit machine-readable JSON or CSV without writing a log file
python3 scan_for_bloat.py --caches --json --no-log
python3 scan_for_bloat.py --docker --csv --no-log

# Emit a reviewable, safety-tiered bash cleanup script (read-only; never auto-executed)
python3 scan_for_bloat.py --all --tier 1 --emit-cleanup --no-log
```

### CLI Options

#### Scan Scope

| Argument / Flag | Description |
| :--- | :--- |
| `directories` | Directories to scan. Defaults to `.` (or common model locations when `--models` is set, or scope-only when `--caches`/`--docker`/`--podman`/`--system` is set). |
| `--include-builds` | Include `dist`, `build`, and `htmlcov` directories. |
| `--models` | Include LLM/ML model caches and weight files. When no directories are specified, scans existing paths from `DEFAULT_MODEL_LOCATIONS`. |
| `--caches` | Include global package, toolchain, and browser caches from `DEFAULT_CACHE_LOCATIONS`. |
| `--docker` | Report Docker disk usage via `docker system df`, `docker system df -v`, and `docker volume inspect`. |
| `--podman` | Report Podman disk usage via `podman system df`, `podman system df -v`, and `podman volume inspect`. |
| `--system` | Report Linux system bloat (`journalctl`, `/var/cache/apt/archives`, disabled Snap revisions, unused Flatpak runtimes, user Trash). |
| `--all` | Enable `--include-builds`, `--models`, `--caches`, `--docker`, `--podman` (when installed), and `--system`. |
| `--all-volumes` | List all non-zero container volumes instead of only the Top 10. |

#### Filtering & Measurement

| Flag | Description |
| :--- | :--- |
| `--min-size SIZE` | Hide items smaller than `SIZE` (e.g., `10MB`, `500KiB`, `1GiB`). |
| `--older-than DURATION` | Only include filesystem/cache items older than `DURATION` (e.g., `24h`, `30d`, `12w`, `6mo`, `1y`). |
| `--top N` | Display only the top `N` largest filesystem/cache items (summaries still reflect all matches). |
| `--exclude PATTERN` | Skip paths matching a glob, directory name, or path prefix (repeatable). |
| `--tier TIERS` | Filter displayed items and summaries by safety tier(s), e.g. `1` or `1,2` (or `T1,T2`). |
| `--disk-usage` | Measure allocated disk blocks (`st_blocks * 512`) instead of apparent size (`st_size`)—useful for sparse files. |
| `--si` | Format sizes in decimal SI units (`kB`, `MB`, `GB`) instead of binary IEC units (`KiB`, `MiB`, `GiB`). |

#### Output, Diff & Logging

| Flag | Description |
| :--- | :--- |
| `--json` | Emit machine-readable JSON output (logs as `.json` unless `--no-log`). |
| `--csv` | Emit machine-readable CSV output (logs as `.csv` unless `--no-log`). |
| `--emit-cleanup` | Emit an annotated bash script grouped by safety tier (Tier 2–4 commented out by default; logs as `.sh` unless `--no-log`). |
| `--diff [FILE]` | Compare current scan results against a prior `.json` or `.log` report (defaults to the most recent file in `logs/`). |
| `--no-log` | Disable writing a report file under `logs/`. |
| `--log-dir DIR` | Override the default `logs/` output directory. |
| `--no-progress` | Disable the live `stderr` scan progress indicator. |
| `-h`, `--help` | Show CLI usage and exit. |

## What Gets Detected

### Development Directories (Default)

- **Python:** virtual environments (`pyvenv.cfg`), Conda environments (`conda-meta`), `*.egg-info`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.tox`, `.nox`
- **JavaScript / Frontend:** `node_modules` (distinguishing ephemeral `~/.npm/_npx/*/node_modules` as Tier 1 vs. project `node_modules` as Tier 2), `.vite`, `.next`, `.nuxt`, `.turbo`, `.parcel-cache`, `.svelte-kit`
- **Context-Aware Multi-Language Ecosystems:**
  - **Rust:** `target/` (only when a sibling `Cargo.toml` exists)
  - **Java / Kotlin / Gradle:** `.gradle/`, and `build/` (when a sibling `build.gradle` or `build.gradle.kts` exists)
  - **.NET:** `bin/` and `obj/` (only when a sibling `*.csproj`, `*.fsproj`, or `*.vbproj` exists)
  - **C/C++:** `cmake-build-*`, `.clangd/`
  - **Infrastructure:** `.terraform/`
- **Reproducibility Checks:** Tier 2 project dependencies automatically check parent directories for lockfiles/manifests (`package-lock.json`, `pnpm-lock.yaml`, `pyproject.toml`, `uv.lock`, `Cargo.lock`, `*.csproj`, `.terraform.lock.hcl`, etc.).

### Optional Build Outputs (`--include-builds`)

- `dist` (Tier 2), `build` (Tier 2), `htmlcov` (Tier 1)

### Global Package, Toolchain & Browser Caches (`--caches`)

- **Python:** `~/.cache/pip`, `~/.cache/uv`, `~/.cache/torch`, `~/.cache/pre-commit`
- **JavaScript:** `~/.cache/pnpm`, `~/.local/share/pnpm/store`, `~/.npm/_cacache`, `~/.npm/_npx`, `~/.cache/yarn`
- **Browsers:** `~/.cache/ms-playwright`, `~/.cache/playwright`, `~/.cache/puppeteer`
- **Go / Rust / JVM / C++:** `~/.cache/go-build`, `~/go/pkg/mod`, `~/.cargo/registry/cache`, `~/.cargo/registry/src`, `~/.gradle/caches`, `~/.m2/repository`, `~/.cache/clangd`
- **ML Caches:** `~/.cache/clip`, `~/.cache/whisper`

### LLM / ML Models & Caches (`--models`)

- **Weight files:** `.gguf`, `.ggml`, `.safetensors`, `.llamafile`, `.onnx` anywhere; plus `.pt`, `.pth`, `.ckpt`, `.bin` when inside recognized ML/model directories (`MODEL_PATH_HINTS`)
- **Model cache directories:** Hugging Face (`models--*`, excluding `.locks`), Ollama (`.ollama/models`), LM Studio (`.lmstudio/models`, `lm-studio/models`), ComfyUI (`ComfyUI/models`), FastEmbed (`fastembed_cache`), vLLM (`.cache/vllm`), Whisper (`.cache/whisper`)
- **Default scan locations** (when `--models` is passed with no positional `directories`):
  - *Models only:* `~/.cache/huggingface`, `~/.cache/lm-studio`, `~/.cache/gpt4all`, `~/.cache/ollama`, `~/.cache/vllm`, `~/.cache/whisper`, `~/.cache/fastembed`, `~/.cache/torch/hub`, `~/.ollama`, `~/.lmstudio`, `~/.local/share/ollama`, `~/.local/share/nomic.ai`, `~/ComfyUI/models`, `~/Downloads`, `~/models`, `/usr/share/ollama`, `/var/lib/ollama`, `/opt`, `/srv`
  - *Dev bloat + models:* `~/projects`

### Container Disk Usage (`--docker`, `--podman`)

- Summarizes total and estimated reclaimable space from `<runtime> system df` with explicit IEC/SI unit notation.
- Enriches volumes via batch `<runtime> volume inspect` with Compose project labels (`com.docker.compose.project`, working dir), anonymous flags, and creation age.
- Categorizes and lists:
  - **Database volumes** (Tier 4 — even when `Links: 0`)
  - **Model / AI volumes and images** (matched via `DOCKER_MODEL_KEYWORDS`)
  - **Top 10 or all volumes** (`--all-volumes`)
  - **Unused images** (dangling `<none>` as Tier 1, tagged unused as Tier 2)
  - **Stopped containers** (Tier 2)
- Warns against blanket `docker volume prune` whenever unused Tier 3/4 volumes exist and prints targeted `volume inspect` / `volume rm` guidance instead.

### Linux System Bloat (`--system`)

- **Systemd journals:** `journalctl --disk-usage` (Tier 1)
- **APT package cache:** `/var/cache/apt/archives/*.deb` (Tier 1)
- **Disabled Snap revisions:** `snap list --all` + `/var/lib/snapd/snaps/*.snap` sizes (Tier 1)
- **Flatpak unused runtimes:** read-only `flatpak uninstall --unused --assumeno` probe (Tier 1)
- **User Trash:** `~/.local/share/Trash/files` (Tier 3 — inspect before emptying)

## 4-Tier Removal Safety Summary

Every scan ends with a unified 4-tier breakdown:

| Tier | Risk Level | Typical Items |
| :--- | :--- | :--- |
| **T1** | Very Low Risk | Auto-regenerated caches (`__pycache__`, `.pytest_cache`, `.vite`, `.next`, `~/.npm/_npx`, global tool caches, dangling images, build cache, apt/journal/disabled snaps) |
| **T2** | Low Risk | Reproducible dependencies & builds (project `node_modules`, virtualenvs, Conda, Rust `target/`, Gradle/.NET/CMake builds, `.terraform`, unused tagged images, stopped containers) |
| **T3** | Medium Risk | Large re-downloadable LLM/ML weights, unused non-DB container volumes (AI/model/UI/app state), user Trash |
| **T4** | High Risk | Active container volumes/images/containers (`Links > 0` / `Used > 0`), and database container volumes (`postgres`, `mysql`, `mongo`, `redis`, etc.) even when `Links: 0` |

## Skipped & Ignored Paths

- **Skipped directory names (`SKIP`):** `.git`, `.svn`, `.hg`, `.locks`, `Trash`
- **Ignored user/tool paths during recursive traversal (`IGNORED_PATHS`):** `~/Applications`, `~/snap`, `~/.vscode`, `~/.antigravity-ide`, `~/.agents`, `~/.gemini`, `~/.codex`, `~/.local/lib`, `~/.local/npm-global`, `~/.local/share/Trash`, `~/.local/share/uv`, `~/.local/share/pnpm`, `~/.local/share/liferea`, `~/.local/share/nautilus-python`, `~/.cache/uv`, `~/.cache/pnpm`, `~/.cache/node`, `~/.cache/typescript` *(note: explicit `--caches` and `--system` targets measure their designated caches directly without double-counting)*
- **Symlinks & scan roots:** Symlinked directories and files are skipped; a scan root itself is never reported as a candidate.

## Output & Logs

By default, every run mirrors stdout to:

```text
logs/scan_for_bloat_<YYYYMMDD_HHMMSS>.<log|json|csv|sh>
```

The `logs/` directory is resolved relative to `scan_for_bloat.py` (override with `--log-dir`, or skip with `--no-log`).

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for a summary of notable changes.

## License

Licensed under the [MIT License](LICENSE).
