# Computer-use automation

interface.ai Assignment A. The model **discovers** a flow on a live UI once. The saved **capability** is what an agent invokes. **Replay is deterministic** — no LLM in the decision loop.

Requires **Python 3.11+**.

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
cp .env.example .env
```

Keys (`.env`, never committed):

| Variable | Needed for |
|---|---|
| `OPENAI_API_KEY` or `GEMINI_API_KEY` | `discover` only |
| `LLM_PROVIDER=openai` (default) or `gemini` | which client `discover` uses |

**Without live model APIs:** replay, evals, the local Harbor/Pioneer core, and the catalog all run. Only `python -m cua discover` calls OpenAI/Gemini.

## Demo path

Exact sequence the brief asks for: a goal → an LLM-driven run → replay of the resulting artifact.

**Terminal 1** — local vendor core (stand-in for a credit-union back office; no real bank, no real PII):

```bash
python -m cua core
```

Harbor: http://127.0.0.1:8765/harbor/  
Pioneer (same product, different labels): http://127.0.0.1:8765/pioneer/

**Terminal 2** — discover (LLM, once):

```bash
python -m cua discover \
  --goal "look up member 12345 and read their current savings balance" \
  --member-id 12345
```

Writes `evidence/discovery/` (logs, screenshots, `artifact.yaml`) and `capabilities/lookup_member_savings.discovered.yaml`.

**Then replay that artifact** (no LLM):

```bash
python -m cua replay --capability lookup_member_savings.discovered --member-id 12345
```

Happy path: `"kind": "success"` and `"savings_balance": "$4,250.18"`.

Exceptional replay (same capability, bad id — a business outcome, not a crash):

```bash
python -m cua replay --capability lookup_member_savings.discovered --member-id 00000
```

The reviewed seed capability (`capabilities/lookup_member_savings.yaml`) is the same flow, handwritten and approved, and is what evals use:

```bash
python -m cua replay --capability lookup_member_savings --member-id 12345
python -m cua replay --capability lookup_member_savings --member-id 00000
python -m cua replay --capability lookup_member_savings --member-id 12345 --tenant pioneer
```

Evals (stop `cua core` first if port 8765 is busy):

```bash
python -m cua evals
# or: pytest evals tests -q
```

## Optional

Human handoff of the **same live session**:

```bash
python -m cua hitl-demo --headed
# other terminal: python -m cua serve
# open http://127.0.0.1:8766/operator/hitl  → Resume
```

Agent-facing catalog:

```bash
python -m cua serve
# GET  http://127.0.0.1:8766/capabilities/tools
# POST http://127.0.0.1:8766/capabilities/lookup_member_savings/invoke
#      {"arguments": {"member_id": "12345"}}
```

Irreversible open-account is `draft`; unattended replay needs `--confirm`:

```bash
python -m cua replay --capability open_sub_account --member-id 12345 --amount 25.00 --confirm
```

Design write-up: [`REPORT.md`](REPORT.md). Run logs: [`evidence/`](evidence/).

## Proxy members

| ID | Result |
|---|---|
| `12345` | Alex Rivera, savings `$4,250.18` |
| `67890` | Jordan Blake, `$890.50` |
| `24680` | Permission denied |
| `00000` | Record not found |
| `12` / `abc` | Validation error |
