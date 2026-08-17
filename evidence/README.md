# Evidence

Regenerate with `python -m cua evidence`.

- `replay_success/` — deterministic replay with typed outputs
- `replay_not_found/` — MEMBER_NOT_FOUND business outcome
- `replay_validation/` — VALIDATION_ERROR business outcome
- `replay_pioneer/` — Harbor artifact on Pioneer via overlay
- `discovery/` — happy-path invoke shape
- `discovery_loop/` — observe/decide/act path (scripted; use `python -m cua discover` for a live LLM run)
- `hitl/` — intervention + recorded human action + resume
- `lookup_member_savings.yaml` — the capability artifact

Logs are redacted. Caller `result.json` still includes typed outputs.
