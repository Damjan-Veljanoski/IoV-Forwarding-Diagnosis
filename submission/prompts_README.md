# Prompts and Role-Scoped Evidence Cards

This project uses two complementary prompt layers, both strictly constrained to the 18 allowlisted observable fields in `configs/evidence_contract.json` (zero ground-truth labels, metadata, or relay identity strings):

## 1. Orchestration Base Prompt Templates (`prompts/*.txt`)
Used by the bounded multi-round orchestration library (`iov_diagnosis/diagnose.py`, `iov_diagnosis/workflow.py`, `iov_diagnosis/single.py`):
- `prompts/specialist.txt` — Role-isolated specialist prompt (`$ROLE`, `$CAUSE`, `$SCOPE`, `$RULES`) enforcing single-cause scoring and exact numeric citation.
- `prompts/correction.txt` — Bounded single-attempt correction prompt triggered only when deterministic citation verification fails.
- `prompts/debate.txt` — Bounded narrow-margin Round-2 peer cross-check and diagnosis revision prompt (with automatic rollback if a revision fails verification).
- `prompts/single_agent.txt` — Matched single-agent prompt receiving the exact union of all four permitted evidence views.

## 2. Fine-Tuned Specialist & Single-Agent Prompts (`scripts/role_views.py`)
Used by the frozen `Qwen/Qwen3.5-9B` `bf16` LoRA specialists (`link`, `congestion`, `mobility`, `witness`) and matched `single_agent` baseline (`B3`):
- **System prompt (`build_specialist_messages` / `build_single_agent_messages`):** Instructs each specialist to inspect only its own permitted observations and shared shortfall summary, preserve provenance (watchdog observations vs. relay self-reports vs. advertised mobility) and explicit missingness, output a single-letter diagnostic class code (`N`, `L`, `C`, `B`, `S`, `U`) as token 0, and follow on the next line with compact JSON copying exact field paths and 6-decimal values from `CITABLE_EXACT`:
  ```json
  {"citations": [{"field": "<exact_reference>", "value": <number>}], "rationale": "<short>"}
  ```
- **User prompt (`render_role_card`):** Renders the role's structured sensor summary, chronological sample arrays, neighbor rows (for `witness`), and exact `CITABLE_EXACT` numeric reference line. A runtime guard (`FORBIDDEN`) asserts that no label-like string ever enters any rendered prompt.
- **Role-scoped rationale templates (`ROLE_RATIONALE`):** Enforce strict domain isolation via `_DISALLOWED_IN_ROLE_RATIONALE` so no specialist rationale can reference sensors outside its own permitted view.
