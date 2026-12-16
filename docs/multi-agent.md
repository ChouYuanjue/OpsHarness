# OpsHarness on multiple agents (Claude Code & Codex)

OpsHarness runs identically on **Claude Code** and **OpenAI Codex**. The diagnosis
logic — skills, staged tools, knowledge, the ground-truth guard — is a single shared
core; each agent only adds a thin adapter layer. This doc covers install, invocation,
and the few agent-specific details.

## Architecture: shared core + per-agent adapters

| Concern | Shared (single source of truth) | Claude Code adapter | Codex adapter |
|---------|----------------------------------|---------------------|---------------|
| Skills | `skills/<name>/SKILL.md` | plugin `skills/` (`.claude-plugin/plugin.json`) | `.agents/skills/` (repo) · `~/.codex/skills/` (global) · `.codex-plugin/plugin.json` |
| Instructions | `AGENTS.md` | `CLAUDE.md` → `@AGENTS.md` | `AGENTS.md` (read directly) |
| Tools / knowledge | `tools/`, `configs/<dataset>/` | — (resolved relative to repo root) | — (same) |
| Ground-truth guard | `hooks/guard-data-access.py` | `hooks/hooks.json` | `.codex/hooks.json` |
| Observability | `observability/` (`markdown_report`, `otel_export`, `run.py`) | `claude_backend` (`session_locator`+`extract`) | `codex_backend` |

OpsHarness is a repo you operate **inside**: `tools/` and `configs/<dataset>/` are
resolved relative to the repo root, so run your agent with this repo as the working
directory on either platform.

## Install

### Claude Code

The repo is a Claude Code plugin. Install it so skills are namespaced as
`/ops-harness:<skill>` and the guard hook is wired:

```
/plugin marketplace add /path/to/OpsHarness
/plugin install ops-harness
```

Or just open Claude Code with this repo as the working directory.

### Codex

**Recommended — project-scoped (no install needed):** clone the repo and run `codex`
from inside it. The committed `.agents/skills/` symlinks make the skills discoverable,
and the committed `.codex/hooks.json` wires the ground-truth guard — **only while your
working directory is this repo.** Other Codex sessions are unaffected.

```bash
bash scripts/install.sh codex          # verify project-scoped setup (default)
bash scripts/install.sh codex --global # OPT-IN: also expose skills in ALL sessions
bash scripts/install.sh uninstall      # remove the global symlinks again
```

`scripts/install.sh both` sets up both agents.

> ⚠️ **Scope matters.** `--global` symlinks the skills into `~/.codex/skills/`, which are
> **user-scoped** — they then appear (and can be implicitly triggered) in *every* Codex
> session, including unrelated projects. Prefer the project-scoped default; use `--global`
> only if you want OpsHarness available everywhere. See **Scoping & disabling** below.

## Invoke a skill

| Skill | Claude Code | Codex |
|-------|-------------|-------|
| setup | `/ops-harness:setup` | `$setup` (or `/skills` → setup) |
| diagnose | `/ops-harness:diagnose "<range>, <desc>"` | `$diagnose "<range>, <desc>"` |
| register-tool | `/ops-harness:register-tool` | `$register-tool` |
| observability | `/ops-harness:observability` | `$observability` |
| evaluate | `/ops-harness:evaluate` | `$evaluate` |
| evolve | `/ops-harness:evolve` | `$evolve` |
| apply | `/ops-harness:apply` | `$apply` |
| verify | `/ops-harness:verify` | `$verify` |

The workflow each skill runs is identical; only the invocation prefix differs. Codex
also supports **implicit** invocation — it can pick a skill from its `description`
when your prompt matches.

**Agent roles** (`agents/evolver.md` · `agents/verifier.md`): on Claude Code these are
plugin subagents — spawn them via the Task tool (`ops-harness:evolver` /
`ops-harness:verifier`), `@`-mention them, or run a whole session as one
(`claude --agent ops-harness:evolver`). On either agent, keep evolution and held-out
verification in separate contexts, using subagents when available or separate
sessions. Transfer only aggregate verifier verdicts back to the evolver; held-out
labels and trajectories remain private. The role `.md` files define the same
workflow on both platforms. For formal verification, use `stage plan --agent-cli codex` with a fixed
model and effort, then `stage replay` as described in [verify](../skills/verify/SKILL.md).

## Scoping & disabling (Codex)

Codex discovers skills from several scopes (verified on codex-cli 0.130.0):

| Scope | Path | Visible in |
|-------|------|-----------|
| Project | `<repo>/.agents/skills/` or `<repo>/.codex/skills/` | only sessions whose cwd is in that repo |
| User (global) | `~/.codex/skills/` | **every** Codex session |
| Admin | `/etc/codex/skills/` | every session, machine-wide |

OpsHarness ships **project-scoped** by default, so it never leaks into unrelated
sessions. If OpsHarness skills show up where you don't want them, you installed them
globally (`--global`, or an older `install.sh`). To control it:

- **Make it project-scoped again (stop the leak):** remove the global symlinks —
  `bash scripts/install.sh uninstall`. The repo
  copy is untouched; OpsHarness still works when you run `codex` inside the repo.
- **Temporarily disable without deleting files:** in `~/.codex/config.toml`, disable each
  skill by path:
  ```toml
  [[skills.config]]
  path = "/abs/path/to/OpsHarness/skills/diagnose"
  enabled = false
  # repeat for setup / register-tool / observability
  ```
- **Per-session:** Codex has no positive "enable for this one run" flag for skills, so the
  project-scoped model *is* the per-session control — only sessions started inside the
  OpsHarness repo see it. To suppress a globally-installed skill for a single run, override
  config inline, e.g.
  `codex -c 'skills.config=[{path="…/skills/diagnose",enabled=false}]'`.

Verify what a given session actually loads (no network needed):

```bash
codex debug prompt-input "hi" | grep -i ops-harness   # lists discovered OpsHarness skills
```

## Ground-truth guard

A `PreToolUse` hook runs `hooks/guard-data-access.py`, which blocks any tool call that
references ground-truth files (`metadata.txt`, `_metadata.txt`, `record.csv`) during
diagnosis. The script is agent-neutral: it recursively scans the tool input for the
blocked patterns and blocks via both the exit-2 and the `permissionDecision: deny`
conventions, so it works for Claude (`Bash`/`Read`) and Codex
(`Bash`/`exec_command`/`shell`/`apply_patch`) alike.

- **Claude:** wired by `hooks/hooks.json` (uses `${CLAUDE_PLUGIN_ROOT}`), active when
  the plugin is installed.
- **Codex:** wired by `.codex/hooks.json` when running inside the repo. To enable it
  globally instead, merge `.codex/hooks.json` into `~/.codex/hooks.json` — note that a
  global hook applies to **all** Codex projects.

## Observability

`observability/run.py` reconstructs diagnosis trajectories from the agent's own session
log. It saves traces locally. Use `--push` to visualize them in Jaeger. `--agent auto` (default)
detects which agent produced the session:

```bash
python observability/run.py                 # current session, auto-detect agent
python observability/run.py --agent codex   # force the Codex backend
python observability/run.py --all-turns     # Codex: every user turn, not just $<skill>
```

Session storage differs per agent (handled by the backends):

| | Claude Code | Codex |
|--|-------------|-------|
| Session log | `~/.claude/projects/<enc-cwd>/<id>.jsonl` | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` |
| Block anchor | `/ops-harness:<skill>` slash command | user turn / `$<skill>` invocation |
| Thinking | signature only (plaintext not persisted) | `encrypted_content` (plaintext not persisted) |

Both backends normalize to the **same** trajectory JSON contract, so the Markdown
report, the OTLP/Jaeger export, and the observability skill are agent-agnostic.

## Troubleshooting

- **Codex doesn't see the skills.** Run `codex` from inside the repo (the `.agents/skills/`
  symlinks are repo-local), or install globally with `bash scripts/install.sh codex --global`.
  Confirm with `/skills` or `codex debug prompt-input "hi" | grep -i ops-harness`.
- **OpsHarness leaks into unrelated Codex sessions.** You installed globally — run
  `bash scripts/install.sh uninstall` to go back to project-scoped. See **Scoping & disabling**.
- **Guard not blocking on Codex.** Ensure you're running inside the repo (so
  `.codex/hooks.json` is discovered) or that you merged it into `~/.codex/hooks.json`.
  Test the script directly: `echo '{"tool_name":"Bash","tool_input":{"command":"cat record.csv"}}' | python3 hooks/guard-data-access.py` should exit 2.
- **`observability --agent auto` picks the wrong agent.** Auto picks the agent whose
  matching session is newest. Force it with `--agent claude|codex`, or pass
  `--session-id` / `--project`.
- **Tools can't find the dataset.** All tool paths resolve relative to the repo root —
  run the agent with this repo as the working directory, and run setup first.
