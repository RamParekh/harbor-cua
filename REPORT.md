# REPORT

## 1. Architecture

The system is a vertical slice of a bank-integration layer: an LLM may operate a legacy UI **once**; production invocation is a typed **capability** replayed without the model.

Boundaries:

- **Surface** (`cua/surface`): perceive and act. Implemented: `WebA11ySurface` (Playwright + accessibility tree, including iframes). Stub: `DesktopSurface` with the same `Action` / `ControlTarget` types.
- **Artifact** (`cua/artifact`): versioned YAML the reviewer and a calling agent can read. Independent of Playwright and of the model transcript.
- **Replay** (`cua/replay.py`): deterministic executor. LLM is not imported on this path.
- **Discovery** (`cua/agent.py`): observe → structured decide → policy → act. Compiles a trace into an artifact (parameterize values, canonicalize `/member/12345` → `/member/:id`).
- **Policy** (`policy.yaml` + `cua/policy.py`): origin allowlist, action allowlist, irreversible patterns, log redaction.
- **Control plane** (`cua/escalation.py`): pause the same browser session, expose it to an operator, resume.
- **Catalog** (`cua/catalog.py`): capabilities as JSON-Schema tools + `POST /capabilities/{id}/invoke`.

Process model: one CLI process plus a local FastAPI core on `:8765`. No queue, no cluster — premature at this scope. Filesystem storage is enough for a reviewable capability library.

Trade-offs:

- **Accessibility tree vs screenshot-CUA.** Screenshots are evidence (and optional LLM context). Replay locators are `role + accessible name`, then text. That still works when markup is tables-in-iframes with no test IDs, and it is the same seam a desktop AXAPI driver would implement. Coordinate clicking is last-resort and marked `fragile`.
- **Local proxy vs public demo site.** A Harbor/Pioneer core lets us inject not-found, validation, permission, timeout, and interstitials without ToS risk or real PII — the failure modes the brief cares about.
- **OpenAI structured JSON vs native computer-use APIs.** Native CUA would blur discovery and replay. Replay must not call a model; the artifact schema is the product.
- **Gemini** is a drop-in `LLMClient`. Same prompt, same `Decision` object.

## 2. Artifact schema

`Capability` (Pydantic, YAML on disk) is the agent-invocable contract:

- `capability_id`, `schema_version`, `vendor_app` (`harbor.core`), `surface_kind`
- `contract.parameters` / `contract.outputs` — what the calling agent supplies and receives
- `steps[]` — ordered actions with `ControlTarget` (ranked locator strategies), `{{param}}` bindings, optional wait/checkpoint, `risk_class`
- `expected_outcomes[]` — strings the core already uses for legitimate business results
- `recoveries[]` — bounded, named handlers (dismiss “System notice”)
- `tenant_overlays[]` — locator/entry rewrites for another institution on the same vendor product
- `success_checkpoint` — do not assume the last click worked
- `approval` — `draft | approved`; unattended catalog invoke requires `approved`

CSS IDs are not the primary locator. A reviewer can read `lookup_member_savings.yaml` and know the flow, the inputs, the outputs, and the failure codes without opening a notebook.

## 3. Determinism & error handling

Replay never asks the model what to do. It resolves locators in strategy order, waits on checkpoints (role/name/text), and classifies the result:

| Kind | Meaning |
|---|---|
| `success` | Checkpoint held; outputs filled |
| `business_outcome` | `MEMBER_NOT_FOUND`, `VALIDATION_ERROR`, `PERMISSION_DENIED`, `SESSION_EXPIRED` — the caller must handle these; they are not crashes |
| `recovered` | A known interstitial was dismissed and the flow continued |
| `hard_failure` | Unexpected page; includes step, expected vs observed, screenshot + a11y dump |
| `escalated` | Policy/irreversible/stuck; intervention id |

Waits are checkpoint-based, not `sleep` as the strategy. Secondary drift (label change) is what overlays are for; the interesting failures are runtime states, which the proxy injects.

## 4. Heterogeneity & multi-tenant

**Surface seam.** The artifact stores `ControlTarget` and `ActionType`, not Playwright calls. `WebA11ySurface` maps `role_name` onto the browser a11y tree (every frame). A desktop driver would map the same fields onto AXAPI/UIA. Observation is a compact aria snapshot, which is closer to what a human (or screen reader) uses than a DOM dump.

**Multi-tenant.** Hundreds of institutions run ~20 apps, many of them the same vendor product. The artifact is keyed by `vendor_app`, not tenant. `tenant_overlays` rewrite accessible names (`Member #` → `CIF`, `Search Member` → `Find CIF`) and `entry_url`. Recorded once on Harbor; Pioneer replays with `--tenant pioneer`. Evals include the negative: the Harbor locators hard-fail on Pioneer without the overlay.

With more time: a locator “fingerprint” per tenant/version (which strategies hit) and a diff that proposes overlay patches when a replay `hard_failure` looks like drift rather than a business outcome.

## 5. Escalation & handoff

Stuck is: checkpoint miss, unknown page, policy block, or an irreversible control. The control plane:

1. Writes an `InterventionRequest` (goal, step, reason, screenshot).
2. Marks the run paused. The Playwright browser context **stays open**.
3. Operator UI (`GET /operator/{run_id}`) can `POST` an action into that same page or the human can use the headed window.
4. Human actions are appended to the intervention.
5. `POST .../resume` sets the event; discovery/replay **continues on the same Playwright session** (retry the step, or execute an irreversible action the operator approved). If the operator never resumes, the result is `escalated` with an intervention id.

This is not co-browsing. The transfer model is exclusive: automation XOR human. `SESSIONS` maps `run_id` → live `WebA11ySurface`. `python -m cua hitl-demo --headed` is the manual drill.

## 6. Safety

`policy.yaml` allowlists `localhost` origins and action types. Off-origin navigation is refused. Controls matching `blocked_name_patterns` never run. Controls matching `irreversible_name_patterns` (`Confirm Open Account`, …) require `--confirm` or a human. Catalog invoke of a `draft` capability returns 403.

Logs and evidence go through `Redactor`: member identifiers, dollar amounts, confirmation numbers, and extra parameter values are masked. Artifacts store `{{member_id}}`, not the live value. Credentials are never written (the proxy has none).

Limits: allowlists are static; there is no runtime DLP model. Screenshot PNGs can still contain on-screen PII — they stay in `/evidence/` as local synthetic-data captures. The proxy uses fake names only.

## 7. Cuts

Left out on purpose:

- Desktop driver (stub + this section instead of a half-working Mac AX demo)
- Full operator console / co-browse
- Queues, multi-tenant control planes, capability registries as a service
- Open-ended LLM recovery on replay failure (dangerous in a core). Bounded single-step recovery is the obvious next add, gated by policy, recorded as evidence
- Codegen of Playwright tests from artifacts
- Production secrets manager

Would build next: overlay auto-proposal from failure diffs; confidence from `evals` stability (N replays) gating `draft → approved`; a one-step assisted fallback.
