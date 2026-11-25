---
paths:
  - "tests/**"
---
# Test rules
- No network in unit tests. Mock the Meta and Gemini clients.
- Use payloads from `fixtures/webhooks/` and photos from `fixtures/cars/`.
- Name tests after the § they cover (e.g. `test_s8_4_cap_blocks_before_call`).
- When adding a guard or safety rule, add its mutation check to docs/TEST_PLAN.md.
