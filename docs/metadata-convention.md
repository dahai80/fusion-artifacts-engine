---
doc_id: fusion-artifacts-engine/metadata-convention
product: fusion-artifacts-engine
class: app
entry: service
doc_type: guide
title: { zh: "元数据约定", en: "Artifact Metadata Convention" }
audience: engineer
status: stable
version: 0.7.13
updated: 2026-12-28
owner: "@dahai"
source_of_truth:
  - docs/metadata-convention.md
  - fusion_artifacts_engine/config.py
---

# Artifact Metadata Convention

Adopted 2026-12-28 (Omni-IO audit gap #1, core-research
`research/omni-io-skills-eval-1227.md`)

## Reserved keys

Producers that write artifacts into the engine SHOULD attach these
top-level metadata keys:

| Key | Type | Meaning |
|-----|------|---------|
| `origin_session` | string | Session id of the producing module (who created the content first). |
| `producer_role` | string | Role that produced the content inside the producing module (`product`, `architect`, `dev`, `qa`, `deploy`, or a module-local role name). |

Both are safe identifiers and are part of the default
`metadata_indexed_keys`, so `metadata_filter` queries on them hit the
json_extract expression index instead of a full scan.

## Content fingerprinting

Do NOT store a `content_fingerprint` metadata key. The canonical
fingerprint is the `content_hash` column on the artifacts row
(sha256-truncated, maintained by the engine on content updates) and is
queried via the `artifact.lookup_by_hash` RPC:

```
{"jsonrpc": "2.0", "id": 1,
 "method": "artifact.lookup_by_hash",
 "params": {"content_hash": "<hash>", "limit": 50}}
```

This guarantees the fingerprint cannot drift from the content and works
across sessions (the audit's dedupe use case).

## Producers

Cross-module producers (fusion-speech early actions, cowork role
outputs, agent-studio role handoffs) attach the reserved keys at
`artifact.create` / `artifact.create_external` time:

```
metadata = {"origin_session": "<session-id>", "producer_role": "dev"}
```

## Consumer accounting (gap #3, open)

Reuse accounting (who looked up what) is intentionally out of scope
here; it needs event-stream integration and is tracked separately.
