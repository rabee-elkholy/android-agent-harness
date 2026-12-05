# Execution Mode, Symbol Surgery, UI Diagnostics & Web-Relay Commands

Follow `.agents/rules/harness-rules.md` and [Public Command Contract](./command-contract.md).

## 1. AST-Safe Symbol Inspection & Surgery (`>350`-Line Files)
```bash
python .agents/harness.py symbol outline --file <path>
python .agents/harness.py symbol read --file <path> --symbol <Class.member>
python .agents/harness.py symbol replace-body --file <path> --symbol <Class.member> --replacement-file <tmp>
python .agents/harness.py symbol insert-after --file <path> --symbol <Class.member> --replacement-file <tmp>
```

## 2. Execution Mode & Stateless Web-Relay Bridge
```bash
python .agents/harness.py execution-mode show --files <csv> [--surfaces <csv>] [--phases <N>] --json
python .agents/harness.py execution-mode set --choice <normal-task|web-task|normal-project|web-project|ask-every-task> --source conversation --proof-reference "<words>"
python .agents/harness.py web-pack [--task-id <id>] [--file <paths...>] [--prompt "<goal>"] [--feature <Name>] [--dirty] [--retry | --retry-failure] [--batch-size <N> | --all-in-one]
python .agents/harness.py web-apply --source conversation --proof-reference "<words>" [--task-id <id>] [--dry-run] [--staged-phase] [--approve-sensitive] [--file <path>]
python .agents/harness.py web-relay status --json
```

## 3. Live Phone E2E, Maestro, Roborazzi, Debug Probes & Companion Workspaces
```bash
python .agents/harness.py e2e <start|add|observe|tap|type|key|swipe|wait|restart|result|need-developer|resume|finish>
python .agents/harness.py maestro <capabilities|run|export-e2e>
python .agents/harness.py roborazzi <capabilities|verify|inspect-tree>
python .agents/harness.py android-ui <capabilities|list|render|hub>
python .agents/harness.py android-inspect <capabilities|studio-status|declaration|usages|analyze|docs-search|docs-fetch>
python .agents/harness.py debug <status|add|arm|install|logs|strip>
python .agents/harness.py workspace <list|add <path>|remove <path>> [--source conversation --proof-reference "<words>"]
```
