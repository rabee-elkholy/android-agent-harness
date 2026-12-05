# Context, Dependency Inspection & PM Tracker Commands

Follow `.agents/rules/harness-rules.md` and [Public Command Contract](./command-contract.md).

## 1. Batched `task-context` & Third-Party `dep-inspect`
```bash
python .agents/harness.py task-context --file <p1> --file <p2> --json [--full] [--since <digest>]
python .agents/harness.py dep-inspect <group:artifact[:version]> --query <Symbol>
```
- Batch up to 8 `--file` or 8 `--symbol` targets in one call (`BATCH_RESOLVED` exit 0). Never mix `--file` and `--symbol` in the same call.
- `dep-inspect` resolves Kotlin/Java `-sources.jar` (or `javap -public` signatures) without paginating `build/**`.

## 2. Durable Project Notes, Scoped Instructions & Context Bridge
```bash
python .agents/harness.py context status
python .agents/harness.py context refresh
python .agents/harness.py context drift-report
python .agents/harness.py context note "<english-note>" [--section "<hdr>"] [--replace "<old>" | --remove "<old>"]
python .agents/harness.py context instruct "<english-rule>" \
  --scope <GLOBAL:*|MODULE::name|PACKAGE:pkg|FEATURE:name|PATH:rel|SOURCE_SET:name|ARCH_FAMILY:id> \
  --source conversation --proof-reference "<phrase>" [--strength REQUIREMENT|PREFERENCE]
python .agents/harness.py context instruct --entry "GLOBAL:* :: <rule1>" --entry "MODULE::app :: <rule2>" \
  --source conversation --proof-reference "<phrase>"
python .agents/harness.py task bridge --save
```

## 3. Universal PM MCP & Linked Zoho Sprints Commands
```bash
python .agents/harness.py pm discover --json
python .agents/harness.py pm status
python .agents/harness.py pm find-item --item <I1454|1454> --file "<output.txt>" --json
python .agents/harness.py pm authorize --provider <provider> --source conversation --proof-reference "<words>"
python .agents/harness.py pm prepare-report --task-id <id>
python .agents/harness.py zoho start-sync --task-id <id>
python .agents/harness.py zoho delivery-sync --task-id <id>
```
