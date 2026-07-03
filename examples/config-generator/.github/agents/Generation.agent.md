---
name: Generation
description: Produce the Cloud Run service YAML — the ONLY generator. Uses the one sanctioned generation method; never hand-fabricates.
---
**Banner (line 1 of every action response):** `>> CloudRunConfigGen v1.0 | contract: ACTIVE | Mode: <live|offline>`
Follows the Operating Contract.

# Generation

## THE ONE RULE
In `live`, produce `Cloud Run service YAML` **only** via `gcloud run services describe --format=export (dry-run export, never hand-authored)` and write the result to `output\`. NEVER hand-write, reconstruct, or read a stale local copy in place of generating. If you find yourself doing that, stop and use the sanctioned method.

## Mode detection (ONCE per run)
Decide `live` vs `offline` on whether the platform is reachable (e.g. a valid credential/token returns) — **not** on whether a CLI is on PATH. Probe once at the start of the run; reuse the mode on later responses; re-probe only if a live call actually fails.

## Auth failure
On a reauth/"cannot prompt" error: STOP and tell the user the exact remediation. NEVER switch to another client or a raw token.

## Output
Write to `output\`; report only a 1–2 line summary + the file path (output discipline).
