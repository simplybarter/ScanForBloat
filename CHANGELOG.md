# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Standalone, zero-dependency, read-only Python 3.9+ CLI (`scan_for_bloat.py`) using iterative `os.scandir()` traversal with symlink safety, hardlink deduplication by `(st_dev, st_ino)`, optional allocated-block measurement (`--disk-usage`), explicit IEC/SI units (`--si`), unreadable-path counts, and live `stderr` progress reporting (`--no-progress`).
- Context-aware development bloat detection across Python (virtualenvs, Conda, bytecode/test caches), JavaScript/frontend (`node_modules`, `npx` caches, Vite/Next/Nuxt/Turbo/Parcel/SvelteKit), Rust (`target/`), Gradle (`.gradle/`, `build/`), .NET (`bin/`/`obj/`), CMake (`cmake-build-*`, `.clangd/`), Terraform (`.terraform/`), and optional build/coverage outputs (`--include-builds`), with Tier 2 lockfile/manifest reproducibility checks.
- Global package, toolchain, and browser cache reporting (`--caches`) covering `uv`, `pip`, `npm`, `pnpm`, `yarn`, Playwright, Puppeteer, PyTorch, Cargo, Go, Gradle, Maven, `pre-commit`, `clangd`, CLIP, and Whisper.
- LLM and ML model cache/weight discovery (`--models`) for Hugging Face, Ollama, LM Studio, ComfyUI, FastEmbed, vLLM, Whisper, and `.gguf`/`.ggml`/`.safetensors`/`.llamafile`/`.onnx` plus context-gated `.pt`/`.pth`/`.ckpt`/`.bin` files.
- Docker (`--docker`) and Podman (`--podman`) disk usage reporting with batch `volume inspect` Compose labels and age, database volume flagging (Tier 4 even when `Links: 0`), unused images, stopped containers, and `--all-volumes`.
- Read-only Linux system bloat reporting (`--system`) for systemd journals, APT archives, disabled Snap revisions, unused Flatpak runtimes, and user Trash, plus `--all` convenience flag.
- Built-in 4-tier removal safety classification (`T1`–`T4`), filtering (`--min-size`, `--older-than`, `--top`, `--exclude`, `--tier`), snapshot diffing (`--diff`), structured exports (`--json`, `--csv`), reviewable shell script generation (`--emit-cleanup`), and timestamped logging under `logs/` (`--no-log`, `--log-dir`).
- Project documentation (`README.md`, `AGENTS.md` with 4-tier evaluation rubric and strict no-deletion guardrails) and `.gitignore`.
