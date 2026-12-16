---
name: apply
description: Compile reviewed self-evolution proposals into an isolated dataset-local stage. Rebuild the candidate from the original baseline and audit the exact edits before replay.
---

# Apply proposals to a stage

Run from the original repository. Only the verifier promotes knowledge to live.
The source baseline must be measured in a pristine stage before applying changes.

## Prepare one directory per atomic edit

Write `configs/<DS>/evolve/proposals/<id>/proposal.md` with the private evidence
record required in Phase 4 of `skills/evolve/SKILL.md`. Keep case references, original
outputs and costs out of the runtime body. Give each amendment a fresh opaque id.
Use a fresh id only for an actual amendment. The stage records each reserved
knowledge version and its proposal set in `stage.json` history. Renaming or
reordering edits that produce the same knowledge does not earn a new trial.
To resume, restore the latest exact proposal set if needed and repeat its source
replay. Earlier results remain available in the numbered reports.
Alongside the private rationale create `edit.json`, for example

```json
{
  "kind": "RULE",
  "action": "update",
  "target": "L2/rules.md",
  "before": "Prefer the largest latency spike.",
  "after": "For synchronous fan-out, compare sibling requests to the same destination before assigning delay to one receiver. Defer when peer coverage is missing."
}
```

- Use a path relative to dataset knowledge. SKEL edits one path in
  `L2/playbook.md`. RULE edits one rule in `L2/rules.md`. OP edits
  `L2/operations/<slug>.md`. TOOL edits `L2/tools/<slug>.md`.
- For `add`, leave `before` empty. For `update` or `delete`, copy one uniquely
  matching preimage verbatim, including any needed Markdown context. Leave
  `after` empty for deletion. Use lowercase letters, digits, underscores and
  hyphens in slugs, starting with a letter.
- Write TOOL as a **natural-language** card. Start with `# <slug> — <purpose>`.
  Provide each heading below with concrete, transferable content. Refine or
  delete stale cards. Never embed a result, benchmark identity or lookup table.

| Heading | What a diagnosis needs |
|---|---|
| `## Trigger` | What observable pattern warrants this scan and when to skip |
| `## Inputs` | Required streams, join keys, clock, units and minimum coverage |
| `## Method` | One bounded computation and the comparison group |
| `## Check` | Predicted direction, falsifying evidence and impact on competing explanations |
| `## Fallback` | How missing telemetry or contradictory evidence changes the decision |
| `## Budget` | Reuse, maximum scan and output size, stopping condition |

## Import a separate author's result

An isolated author may return one JSON object with `decision` (propose or
abstain), a private `rationale`, `references` and the typed `edit` above.
See `evolve.authorship.schema(refine=False)` or use `refine=True` for a
baseline/candidate pair. Each reference specifies query, side, event and role
(support or control). Include two distinct supporting incidents for a proposed
edit. The host keeps the digest returned by `stage brief` or `stage refine`.

```bash
python evolve/run.py stage draft --stage <id> --proposal p1 \
  --response <reply.json> --brief-digest <digest> --source-manifest <sources.json>
```

Use the same original sources for a brief. For a refinement, omit the source
arguments and keep the measured candidate in place until import. Draft creation
rebuilds the comparison, rechecks the references, and saves a fresh private
proposal without editing either knowledge tree. An abstention creates no
proposal. Review the actual commands, contrary evidence, and deployed wording
before proceeding. Matching the expected digest does not authenticate the
author or establish that the evidence supports the claim.

## Compile and inspect

```bash
python evolve/run.py stage apply --stage <id> --proposal p1 --proposal p2
python evolve/run.py stage audit --stage <id>
python evolve/run.py stage diff --stage <id>
```

Supply the **complete ordered set** to retain each round. The compiler checks the
previous receipt, constructs the next candidate from the unchanged live baseline
and removes omitted edits. To isolate a regression, retry with the smallest retained
set justified by the source evidence. Keep earlier proposal directories immutable
until the stage closes. Never change a staged file by hand or modify the shared
skills, tools, L1, scorer, prompts, labels or verification bed.

Read the resulting diff. Check evidence quality, answer leakage, obsolete references
and scope manually even after a successful audit. A receipt proves the edits match
the files. Only measured gains and the verifier's independent gate justify promotion.
Return the stage id and diff to the evolver for replay.
