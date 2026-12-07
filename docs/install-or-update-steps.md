# Android Agent Harness chat installer: Phases 3-5

Printed by `python <kit-dir>/harness_cli.py chat-steps --repo <app-root>` after Phase 2 of `install-or-update-prompt.md`, with this installation's paths filled in.

## Phase 3: Setup discovery & interview (INSTALL only)
UPDATE keeps saved answers; skip to Phase 4.
Run: `python <kit-dir>/agents/scripts/setup_wizard.py questions --repo <app-root>`
Ask only the returned setup questions (`recommended` marks defaults); answers use each option's `id`.
Context preview: `python <kit-dir>/harness_cli.py context preview --repo <app-root>`.

## Phase 4: Lifecycle approval and execution
**STOP AND WAIT FOR EXPLICIT DEVELOPER APPROVAL.**
- INSTALL: create `<temp-answers>.json` outside `<app-root>`, then run:
  `python <kit-dir>/harness_cli.py init --repo <app-root> --kit <kit-dir> --answers-json <temp-answers>.json`
  (For upgrading a v1.x installation, add `--replace-legacy`.)
  It backs up any pre-existing adapters, installs `.agents/`, `.agents/hooks.json` (`PreToolUse`), `AGENTS.md`, and `GEMINI.md` (when selected), and records `.harness-setup/ownership-v2.json`.
- UPDATE: `python <kit-dir>/harness_cli.py update --repo <app-root> --kit <kit-dir> --no-refresh`
  Preserves state, answers, notes, and developer instructions, prunes obsolete v1 artifacts, and rolls back on failure. Add `--discard-local-edits` only if explicitly requested for `.agents/` edits.

## Phase 5: Verification
Run: `python <kit-dir>/harness_cli.py doctor --install-check --repo <app-root> --kit <kit-dir> --json`
Optional local Git commit guard: ask if the developer wants `python .agents/harness.py pre-commit --install`.
On success show 0 changed app files and the installed version (`v2.0.0`).
END OF STEPS (Phases 3-5).
