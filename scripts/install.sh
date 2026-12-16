#!/usr/bin/env bash
# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

# OpsHarness installer — make the skills + ground-truth guard discoverable by your agent.
#
#   scripts/install.sh [codex|claude|both]   (default: both)
#   scripts/install.sh codex --global        opt-in: also expose skills in ALL Codex sessions
#   scripts/install.sh uninstall             remove global Codex symlinks (back to project-scoped)
#
# OpsHarness is a repo you operate *inside*: its tools live under tools/ and per-dataset
# artifacts under configs/<dataset>/, all resolved relative to the repo root. So the skills
# only do useful work when the agent runs with this repo as the working directory.
#
# DEFAULT = PROJECT-SCOPED (recommended): OpsHarness loads only when you run your agent
# inside this repo, via the committed `.agents/skills/` (Codex) and `.claude-plugin/`
# (Claude). Other sessions/projects are unaffected — no global leakage.
#
# --global (Codex only): additionally symlink the skills into ~/.codex/skills so they
# appear in EVERY Codex session's /skills picker. Convenient, but they then show up (and
# can be implicitly triggered) in unrelated projects. Undo with `scripts/install.sh uninstall`.
#
# Idempotent and safe to re-run.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS=(diagnose setup register-tool observability evaluate evolve apply verify)

info() { printf '  %s\n' "$*"; }
ok()   { printf '\033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '\033[33m!\033[0m %s\n' "$*"; }

# Parse: first non-flag arg = target; --global flag toggles global symlinks.
TARGET="both"; GLOBAL=0
for arg in "$@"; do
  case "$arg" in
    --global) GLOBAL=1 ;;
    codex|claude|both|uninstall) TARGET="$arg" ;;
    *) echo "usage: $0 [codex|claude|both|uninstall] [--global]" >&2; exit 2 ;;
  esac
done

global_links() {  # action: "add" | "rm"
  local dir="$HOME/.codex/skills"
  local s link target
  if [ "$1" = "add" ]; then
    [ -d "$HOME/.codex" ] || { warn "~/.codex not found — is Codex installed?"; return 1; }
    mkdir -p "$dir"
  fi
  for s in "${SKILLS[@]}"; do
    link="$dir/ops-harness-$s"
    target="$REPO_ROOT/skills/$s"
    if [ -L "$link" ] && [ "$(readlink "$link")" = "$target" ]; then
      if [ "$1" = "rm" ]; then unlink "$link"; fi
    elif [ "$1" = "add" ]; then
      if [ -e "$link" ] || [ -L "$link" ]; then
        warn "Leaving existing path untouched: $link"
      else
        ln -s "$target" "$link"
      fi
    fi
  done
}

install_codex() {
  printf '\n== Codex ==\n'
  # Project-scoped discovery is committed (.agents/skills/ → ../../skills/). Sanity-check it.
  local missing=0
  for s in "${SKILLS[@]}"; do [ -e "$REPO_ROOT/.agents/skills/$s/SKILL.md" ] || missing=1; done
  if [ "$missing" = 0 ]; then
    ok "Project-scoped skills ready (.agents/skills/). Run 'codex' inside $REPO_ROOT."
  else
    warn ".agents/skills/ links missing — recreating."
    mkdir -p "$REPO_ROOT/.agents/skills"
    for s in "${SKILLS[@]}"; do ln -sfn "../../skills/$s" "$REPO_ROOT/.agents/skills/$s"; done
    ok "Recreated .agents/skills/."
  fi
  if [ "$GLOBAL" = 1 ]; then
    global_links add
    warn "Global install: OpsHarness skills now appear in ALL Codex sessions."
    info "Undo with: scripts/install.sh uninstall"
  else
    info "Skills are project-scoped — they will NOT appear in unrelated Codex sessions."
    info "Want them everywhere? re-run with: scripts/install.sh codex --global"
  fi
  info "Ground-truth guard: the committed .codex/hooks.json applies when you run Codex"
  info "  inside this repo. To enable it globally, merge it into ~/.codex/hooks.json."
}

install_claude() {
  printf '\n== Claude Code ==\n'
  info "This repo is a Claude Code plugin (.claude-plugin/plugin.json)."
  info "Install it so skills are namespaced /ops-harness:<skill> and the guard hook is wired:"
  info "    /plugin marketplace add $REPO_ROOT   then   /plugin install ops-harness"
  info "Or run Claude Code from inside this repo to use it directly."
  ok "Claude setup info printed (no global changes made)."
}

case "$TARGET" in
  codex)     install_codex ;;
  claude)    install_claude ;;
  both)      install_codex; install_claude ;;
  uninstall) printf '\n== Uninstall (global Codex symlinks) ==\n'
             global_links rm
             ok "Removed global links owned by this checkout." ;;
esac

printf '\n'; ok "Done."
