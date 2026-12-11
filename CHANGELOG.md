---
doc_id: fusion-artifacts-engine/changelog
product: fusion-artifacts-engine
class: app
entry: service
doc_type: changelog
title: { zh: "变更日志", en: "Changelog" }
audience: engineer
status: draft
version: 0.7.24
updated: 2026-11-28
owner: "@dahai"
source_of_truth:
  - CHANGELOG.md
---

# Changelog

All notable changes to fusion-artifacts-engine are documented here.

## 0.7.30 - 2026-12-11

### Fixed

- Issues #167/#168 (PR #169, both found during the #166 production deploy):
  - #167 — `_flatten_yaml_config` now logs a WARNING naming unknown keys under known sections and unknown top-level sections before skipping them. A typo like `storage.storage_root` used to be stripped silently and the engine fell back to `~/.fusion/artifacts` with zero trace. No merge/override semantics change; the shipped `default_config.yaml` produces zero warnings.
  - #168 — the cl100k_base BPE ranks blob ships as package data (`tokenizer/cl100k_base.tiktoken`, sha256 `223921b7…` pinned by test, identical to what tiktoken's registry pins). `_get_encoder` builds `tiktoken.Encoding` directly from the bundled blob — no network on the token-count path, so hosts that cannot reach openaipublic no longer hang the first `artifact.create` until the 30s RPC timeout. `get_encoding` remains a fallback only when the bundle is missing. PyInstaller spec bundles the tokenizer dir for the release binaries. Special-token constants mirror the tiktoken 0.12+ registry (the legacy `openai_public` plugin maps ENDOFTEXT to the empty string — the registry dropped it; keeping it makes every `encode()` raise). 8 new tests; 794 total.

## 0.7.29 - 2026-12-10

### Added

- Issue #163 (PR #164): chat-produced HTML artifact persistence + preview URL. `POST /api/v1/artifacts/html` accepts `{html, name?, origin?, session_id?, ...}` and returns `{id, url, share_url}` — the html is persisted as a regular versioned `html` artifact in the engine file store plus an auto-created view share; the site's preview iframe can now use `src={url}` instead of an ephemeral `srcDoc`. `origin` is stamped as `source_module` provenance (default `chat-html`, queryable via `artifact.list_by_source`) and `metadata.origin`; optional `project_id`/`owner_user_id`/`workspace_id`/`workflow_run_id`/`idempotency_key` forward to `artifact.create` (replay dedupe shared). Preview served by new public `GET /s/{share_id}/raw` (same public rate-limit bucket as the share page): stored content returned byte-for-byte with no sanitization, contained by a `Content-Security-Policy: sandbox allow-scripts` header (opaque unique origin even when opened directly); HTML-only (404 otherwise) and dies with the share (revoke → 410). Storage-shim decision: the engine serves content unchanged — no shim injection or stripping; callers keep their own localStorage shim (documented in README/README_CN). Retention: chat-origin artifacts are ordinary artifacts — the existing recycle bin + `security.recycle_retention_days` GC covers them, no separate policy. 10 new tests; 786 total.

## 0.7.28 - 2026-12-09

### Changed

- Issue #160 / W4-W7 (office ingest consolidation, per the office-stack consolidation plan in fusion-office docs/optimize-6-all-1209.md): office-api (:11492) is the single OOXML engine.
  - W4 — new `office_api_client.py`: pure-stdlib (urllib) client for the office-api `/v1` endpoints with exponential-backoff retries on transient errors, 4xx (except 429) treated as permanent, NDJSON stream consumption, Bearer auth from env.
  - W5 — dual-write shadow mode: local parse output compared byte-for-byte against office-api (divergence/match logged, never breaks ingest). Byte-identical on docx/xlsx/pptx after porting the trailing-empty-cell trim to the local xlsx parse (openpyxl read_only pads rows to max_col).
  - W6 — cutover: the in-process python-docx/openpyxl/python-pptx parse and regenerate paths in `office_ingest.py` are deleted. Ingest always extracts via office-api (NDJSON stream above 50MB). `OFFICE_INGEST_MODE` defaults to `remote`; `shadow`/`local` remain as rollback switches, with `local` refusing loudly instead of silently degrading. `.outbox/` write-back export is now opt-in via `FUSION_OFFICE_OUTBOX_ENABLED=1` and always uses office-api `/v1/{fmt}/write`.
  - W7 — gate tests (`tests/test_w7_gates.py`) pin: no local OOXML imports in `office_ingest.py`, remote default, outbox gate. 776 tests; Golden Corpus shadow probe matched byte-identical on all three formats before cutover.

## 0.7.27 - 2026-11-30

### Fixed

- Issue #157 (PR #158): `artifact.create` RPC dropped `source_module` / `workspace_id` / `workflow_run_id` — `engine.create_artifact` now accepts and threads the three provenance fields, and the RPC layer forwards them (absent = NULL, unchanged for existing callers). Round-trip test pins RPC create with provenance appearing in `artifact.list_by_source` scoped by `workspace_id`/`workflow_run_id`. (Backfilled with this release: the 0.7.27 bump commit missed the client/webui/client-rpc package.json files and this CHANGELOG entry — all three are now at 0.7.28.)

## 0.7.26 - 2026-11-29

### Changed

- Issue #154 (vision hardening carry-over from the superseded #146 review):
  - New `ai.vlm_max_image_bytes` config (default 5242880 = 5MB decoded) enforced in `vision._to_data_url` on every input branch — data URL, bare base64, http(s) download, local file. Oversized payloads fail fast with a loud `-32004` business error instead of passing the body-limit check and blowing up inside the VLM request. Unit tests on both sides of the cap for data-URL/base64 and local-file branches, plus a no-cap backward-compat test and an RPC-level oversized-image test.
  - README/README_CN/config-reference: documented the cap, and noted that the empty `ai.vlm_model` fallback is the hardcoded Qwen2.5-VL constant — production deployments should pin the model explicitly.
  - Item 3 of the issue (eval contract check) required no change: the fusion-eval a31-vision-* verifiers drive the shipped `artifact.create_from_image` + `artifact.get_content` surface; no reference to the superseded `image_input`/`vision_status` contract exists.

## 0.7.25 - 2026-11-29

### Fixed

- client-rpc (#145): the stored default `fetch` reference was called without a receiver, which throws `TypeError: Failed to execute 'fetch' on 'Window': Illegal invocation` in browsers (Bun/Node tolerate it — the package's own tests never caught it). The default is now bound at construction (`fetch.bind(globalThis)`); a caller-provided `options.fetch` is untouched.

### Changed

- Issue #144 (tenant scoping for listings): `artifact.list_recycle` now accepts the same `filters` set as `artifact.list_all` (shared `_artifact_filter_conditions` builder in storage — `owner_user_id`, `project_id`, `type`, `kind`, `name_search`, etc.); the `owner_user_id` filter on `artifact.list_all` storage (already present) is covered by a regression test. New `enforce_caller_scope: true` param on both listing RPCs derives `owner_user_id` from the request's `caller_user_id` (gateway-stamped identity) instead of trusting client filters — defense in depth for per-tenant proxies; missing `caller_user_id` with the flag on is `-32602`. Contract documented in `docs/acl-semantics.md`.

## 0.7.24 - 2026-11-29

### Fixed

- #142 hotfix: `artifact.create_from_image` with a base64 image longer than NAME_MAX (255) crashed with a bare `-32603 internal error` — `Path.is_file()` raises `OSError [Errno 63] "File name too long"` instead of returning `False`. The stat call is now guarded and falls through to the base64 branch; regression test with a >255-char blob (caught live on a 96×96 PNG release smoke; the 1px test blobs masked it).

## 0.7.23 - 2026-11-28

### Added

- Issue #142 (multimodal chain E2E): `artifact.create_from_image` — image in, structured artifact out, on the live stack.
  - `vision.py` — image normalization (data URL / bare base64 / `http(s)` URL download with MIME check / local file path resolved against the engine process CWD) + async VLM call to fusion-mlx's OpenAI-compatible `/v1/chat/completions` with `image_url` content parts. A path-shaped input that does not exist fails with an explicit "local image file not found" hint (engine CWD, not the caller's — live repro from the eval harness where the agent passed a workspace-relative path).
  - `rpc/methods.py` — `artifact.create_from_image`: creates a markdown artifact (type `mermaid` when the VLM emits a ```mermaid fence), stamps `_idempotency_key` and publishes `artifact.created`; `idempotency_key` replay dedupe shared with `artifact.create` via the new `_idempotent_replay` helper (dedupe happens before the VLM call — replays never spend inference); VLM failures map to `-32004` with the cause inline and no artifact is left behind. Config: `ai.vlm_model` (default `mlx-community/Qwen2.5-VL-7B-Instruct-4bit`).
  - `contract/rpc-surface.json` regenerated (65 methods) + client-rpc allowlist entry; README/README_CN method table + AI section, config-reference `ai` section (incl. `vlm_model`).
  - Verified live: real Qwen2.5-VL-7B on fusion-mlx :11434 analyzed a generated PNG; artifact content carried the ground-truth description; public share returned 200. Eval regression: 5 `artifacts-a31..a35-vision-*` core tasks in fusion-eval (color-file / color-dataurl / text-OCR / diagram→mermaid / idempotent replay) with hidden verify scripts hard-asserting VLM output against the live daemon.

## 0.7.22 - 2026-11-28

### Added

- Issue #141 (P2 of the consolidation RFC fusion-office#64): official TypeScript client + cross-repo contract CI + ACL semantics + offline-reconciliation idempotency.
  - `client-rpc/` — `@fusion/artifacts-client`: typed JSON-RPC client over `:11451` covering the core/lifecycle/recycle-bin/share/snapshot method groups (24 typed helpers; everything else via the generic `call()`), `RpcError` with the layered business codes, `RETRY_SAFE_READ` policy constant.
  - `contract/rpc-surface.json` — the JSON-RPC surface extracted from `RPCHandler._build_methods` by `ci/gen_rpc_surface.py` (AST, no engine instantiation). One file, two repos: the bun contract test asserts wrapped + allow-listed coverage exactly equals the surface (bi-directional — gaps and phantoms both fail), so contract drift fails the PR that caused it. New ci.yml `ts-contract` job (bun install/test/typecheck).
  - `docs/acl-semantics.md` — multi-tenant field contract (`caller_user_id`/`owner_user_id`/`project_id`), IDOR enforcement semantics, adversarial examples (cross-tenant reads/writes → `-32006`), per-method retry-safety table for offline reconciliation.
  - Engine-side idempotency: `artifact.create` accepts `idempotency_key`; replay within the same session/project returns the original artifact with `deduplicated: true` instead of duplicating (key stored in metadata `_idempotency_key`).
  - Verified live: TS client smoke against the production daemon (create + keyed replay dedup + delete cleanup); 751 tests green.

## 0.7.21 - 2026-11-26

### Added

- Cross-OS release binaries: every `v*` tag now builds self-contained PyInstaller executables for Linux x86_64, Windows x86_64, and macOS arm64 and attaches them to the GitHub Release — no Python required to run the daemon. `packaging/fusion-artifacts-engine.spec` bundles `default_config.yaml` + `webui_dist` (resolved via the package-relative `_PACKAGE_DIR`/`_WEBUI_DIST` paths), the `tiktoken_ext.openai_public` plugin hidden import, and the dist-info so `version` reports the real release (importlib.metadata has no registry inside a one-file bundle); `setuptools`/`pkg_resources` excluded (drops the fragile `pyi_rth_pkgres` runtime hook — the engine never imports them). `.github/workflows/release.yml` gains a 3-OS build matrix with a `version` smoke test per OS; the release job now waits for binaries (`needs: binaries`) and uploads them (`--clobber` for rerun idempotency). Verified locally on macOS arm64: built binary reports 0.7.21 and pings the live daemon.

## 0.7.20 - 2026-11-26

### Changed

- Enforce the no-docstring convention in CI (PR #138, refs #135): `ci/check_docstrings.py` walks all Python sources with AST and fails on any module/class/function docstring; wired into ci.yml. No runtime behavior change.

## 0.7.19 - 2026-11-26

### Changed

- Mark user-facing Chinese render strings in visual_primitives with i18n markers (refs dahai80/fusion#9, PR #136) — no behavior change; the rendered SVG labels stay Chinese per the round-17 UI-string decision. Follow-up to the 2026-11-26 audit (#134/#135): source + tests verified free of Chinese comments and docstrings; `logs/` process-data residue truncated.

## 0.7.18 - 2026-11-25

### Added

- PyPI + Homebrew distribution. `.github/workflows/pypi.yml` publishes sdist+wheel to PyPI via Trusted Publishing (OIDC) on `v*` tags (one-time trusted-publisher registration on pypi.org required); `readme` metadata added to pyproject so the PyPI page renders README.md. `Formula/fusion-artifacts-engine.rb` (repo doubles as a tap: `brew install dahai80/fusion-artifacts-engine/fusion-artifacts-engine`) builds from a release tag into an isolated Homebrew venv; `HOMEBREW_PIP_INDEX_URL` passthrough for mirror networks. Verified end-to-end locally: fresh-venv wheel install + CLI smoke, `brew install` + `brew list/info`.

### Fixed

- Issue #131: pptx write-back lost slide titles — `_parse_pptx` flattened the title into body lines, so `markdown_to_pptx` regenerated decks with an empty title placeholder. Titled slides now emit the title as the section heading (`## <title>`; untitled slides keep the stable `## Slide N` anchor) and the title shape is skipped in body extraction (shape_id compare — `shapes.title` returns a fresh wrapper per access, identity comparison never matches). Regression test: real pptx → parse_office → markdown_to_pptx → title placeholder equals source title. docx/xlsx roundtrip fidelity unchanged.
- `fusion-artifacts-engine status` misreported a healthy daemon as "Not running" when `FUSION_ARTIFACTS_API_KEY` was unset: the probe pinged unauthenticated instead of falling back to `config.api_key` (same C-4 precedence as rpc/server.py, same bug class as the start.sh probe fixed in 0.7.15). `test_status_not_running` now isolates from any real daemon/config on the machine.

## 0.7.17 - 2026-11-25

### Added

- Issue #128: pptx write-back. `markdown_to_pptx` (in-process python-pptx, same pattern as docx/openpyxl) regenerates a deck from patched markdown — headings become slide titles, paragraphs fill the body placeholder, markdown tables render as pptx tables. `maybe_write_back` now dispatches pptx to `.outbox/{artifact_id}_v{num}.pptx`; the user's original file is never touched. Note: fusion-office office-api has no `/v1/pptx/write` endpoint (upstream issue filed), so generation is in-process.
- Issue #129: first-class library search + archive retry. New RPC `artifact.search_library` (query, top_k, threshold, hybrid, filters) queries fusion-rag synchronously over archived versions and merges hits with local metadata rows (`source: rag|metadata`, ranked by score); rag outage degrades to metadata-only with `rag_status: unavailable|disabled|ok`. Archive failures are no longer log-only: recorded in `metadata.rag_archive` (`{failed, last_error, status, updated_at}`) and retryable via new RPC `artifact.retry_archive` (returns `retried`/`failed`/`status`).

## 0.7.16 - 2026-11-16

### Changed

- CI retrofit per fusion#2 checklist (issue #126): `concurrency` groups with `cancel-in-progress` on ci.yml/docs.yml, serialized (non-cancel) release.yml; pip cache on `setup-python` keyed on `pyproject.toml`. Sharding/tiered gate assessed as not warranted (single matrix job, ~3 min suite).

## 0.7.15 - 2026-11-13

### Fixed

- Issue #124: `render.visual` dsl-object path now schema-validates (`validate_dsl_object` in `dsl_parser.py`, fusion_core first, in-repo fallback when absent) — an incomplete DSL dict reports `valid: false` with a non-empty `errors` list instead of silently rendering with `valid: true`. Render always still returns HTML via the 3-level fallback chain.
- start.sh health probe: bare system `python3` without PyYAML could not read `security.api_key` from config and pinged unauthenticated (401), misreporting a healthy daemon as `not running`. Regex fallback added for the key read.

## 0.7.14 - 2026-11-07

### Docs

- Adopt the fusion docs-system v1.1 contract (app x service): added `docs/product-page.md`, `docs/get-started.md`, `docs/api-reference.md`, `docs/config-reference.md`, `docs/troubleshooting.md`; added 12-key frontmatter to all in-scope markdown files; added `ci/validate_docs.py` and `.github/workflows/docs.yml`.
- Corrected docs to match the live RPC surface: `artifact.create` requires `name` (not `title`); `/metrics` auth header is `X-Metrics-Token` (not `X-API-Token`).
