# Evidence

Saved example artifact: `lookup_member_savings.yaml` (also `discovery/artifact.yaml` from the live LLM run).

| Path | What it is |
|---|---|
| `discovery/` | Genuine LLM discovery: `run.jsonl` (`observe` / `decide` / `thought`), screenshots, compiled `artifact.yaml` |
| `replay_success/` | Deterministic replay, typed `savings_balance` |
| `replay_not_found/` | `business_outcome` / `MEMBER_NOT_FOUND` |
| `replay_validation/` | `VALIDATION_ERROR` |
| `replay_pioneer/` | Same Harbor artifact on Pioneer via overlay |
| `hitl/` | Intervention on the live session + recorded human action |
| `discovery_loop/` | Same agent loop with scripted decisions (no paid tokens) |

`python -m cua evidence` refreshes replay/HITL folders. It does **not** overwrite `discovery/` — that folder is only from `python -m cua discover`.
