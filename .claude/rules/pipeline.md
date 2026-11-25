---
paths:
  - "app/pipeline/**"
  - "app/worker.py"
  - "app/guards.py"
---
# Pipeline rules
- Read docs/PRESERVATION_RULES.md before changing prompts or verification.
- Every paid call (vision or edit) goes through `guards.charge(kind)` first (§8.4).
- Max 2 edit calls per photo. Never send an output that failed verification (§6.3).
- Pass = AI judge pass AND similarity pass (§6.1, §6.2). Invalid model JSON is a fail.
- Model IDs and thresholds from config, never hardcoded.
- Prompt changes: rerun on the full fixture set, note results in session.md, record a final pick in DECISIONS.md.
- Release the per-user lock in `finally`.
