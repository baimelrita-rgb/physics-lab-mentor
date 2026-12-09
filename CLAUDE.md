# Physics lab mentor · notes for Claude

Start with [HANDOFF.md](HANDOFF.md): current state, how to run, decisions, open questions and the next step
(section 6; the v2 plan is docs/23-change-plan-v2.md, the gaps against the requirements docs/25-gap-report-v2.md).

- The product owner works in Hebrew. Report progress in Hebrew, step by step, without asking for approval between steps.
- UI text is Hebrew, RTL. Use correct grammatical gender in student-facing text.
- Content lives in data (`content/`, `content/brains/`), not in code. A new exercise or station should need no code change.
- Never put text that reveals the answer on a student screen (`leak_terms` on the hypotheses in `content/brains/knowledge.yaml`, read through `brains.leak_terms()`).
- Before every commit: `cd apps/api && python3 -m pytest -q` passes and `cd apps/web && npm run build` is clean.
  For screen changes, check in a browser (Playwright, tablet emulation) and look at a screenshot.
- Tests run with `AI_PROVIDER=off`. Without `ANTHROPIC_API_KEY` the app uses the simulated provider (approved texts only).
- Never commit secrets, and never write a model identifier in commits, code or docs.
