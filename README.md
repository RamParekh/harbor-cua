# Computer-use automation — Harbor Core

interface.ai Assignment A. The model **discovers** a flow on a live UI. The saved **capability** is what an agent invokes. **Replay is deterministic** (no LLM in the decision loop).

Requires **Python 3.11+** (3.12 used in development).

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
cp .env.example .env   # paste OPENAI_API_KEY or GEMINI_API_KEY — required for discover
```

Replay, evals, and the local core **do not** need a model key.

## Demo path

Terminal 1 — local vendor core (two tenants, no real bank, no real PII):

```bash
python -m cua core
```

Harbor: http://127.0.0.1:8765/harbor/  
Pioneer (same product, different labels): http://127.0.0.1:8765/pioneer/

Terminal 2 — discover (LLM, once):

```bash
python -m cua discover \
  --goal "look up member 12345 and read their current savings balance" \
  --member-id 12345
```

Set `LLM_PROVIDER=openai` (default) or `gemini` in `.env`.

Terminal 2 — replay (no LLM):

```bash
python -m cua replay --capability lookup_member_savings --member-id 12345
python -m cua replay --capability lookup_member_savings --member-id 00000
python -m cua replay --capability lookup_member_savings --member-id 12345 --tenant pioneer
```

Evals:

```bash
python -m cua evals
# or: pytest evals tests -q
```

Capture `/evidence` without a model:

```bash
python -m cua evidence
```

Agent-facing catalog (tools + invoke):

```bash
python -m cua serve
# GET  http://127.0.0.1:8766/capabilities/tools
# POST http://127.0.0.1:8766/capabilities/lookup_member_savings/invoke
#      {"arguments": {"member_id": "12345"}}
```

Human handoff of the **same live session**:

```bash
python -m cua hitl-demo --headed
# other terminal: python -m cua serve
# open http://127.0.0.1:8766/operator/hitl  → Resume
```

Irreversible open-account is `draft` and blocked unattended unless `--confirm`:

```bash
python -m cua replay --capability open_sub_account --member-id 12345 --amount 25.00 --confirm
```

## What is in the box

| Path | Role |
|---|---|
| `apps/legacy_core/` | Hostile CU/bank UI: tables, iframe, no test IDs, injected faults |
| `capabilities/*.yaml` | Versioned, reviewable artifacts |
| `cua/surface/` | Accessibility-tree driver (`DesktopSurface` is a stub) |
| `cua/replay.py` | Deterministic executor + outcome taxonomy |
| `cua/agent.py` | Observe → decide → act discovery |
| `cua/policy.py` | Origin/action allowlist, irreversible gating, redaction |
| `cua/escalation.py` | Pause / operator / resume on one Playwright session |
| `cua/catalog.py` | Callable capability catalog |
| `evals/` | Golden outcomes, overlay, stability, scripted discovery |
| `evidence/` | Logs, screenshots, results |
| `REPORT.md` | Design write-up |

## Members in the proxy

| ID | Result |
|---|---|
| `12345` | Alex Rivera, savings `$4,250.18` |
| `67890` | Jordan Blake, `$890.50` |
| `24680` | Permission denied |
| `00000` | Record not found |
| `12` / `abc` | Validation error |

No network calls except the LLM provider during `discover`.
