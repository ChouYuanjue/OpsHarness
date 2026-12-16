# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Auditable headless coding-agent calls for baseline learning and diagnosis.

No model API is called directly. Every invocation starts a fresh agent session;
the caller supplies the isolated, already prepared workspace. CLI sandbox flags
are not a guarantee of read isolation: use separately mounted workers for a
strict experimental information boundary.

The checked CLI interfaces (Codex 0.152.1, Claude Code 2.1.220) support the
nonpersistent-session switches used here. Codex's memories feature is disabled;
Claude only loads project settings and disables slash-command skills. These
controls do not prove that global instructions, plugins, MCP servers or all
provider-side memory are absent. Use clean agent homes and explicit provider-only
configuration in isolated workers. Codex still loads provider/profile settings;
Claude user-settings apiKeyHelper configuration must instead be provisioned in
the worker without importing unrelated customizations. Normal auth files and
environment-based provider credentials are preserved.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import subprocess
import time


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _sum_known(values):
    return sum(values) if values and all(v is not None for v in values) else None


def _load_json(text):
    def reject_constant(value):
        raise ValueError(f"non-finite JSON number: {value}")
    return json.loads(text, parse_constant=reject_constant)


def _usage(raw: list[dict], agent: str) -> dict:
    """Keep absent counts unknown; Codex input includes its cache-read count."""
    def total(key):
        return _sum_known([_count(item.get(key)) for item in raw])

    input_tokens = total("input_tokens")
    cached = total("cached_input_tokens" if agent == "codex" else "cache_read_input_tokens")
    written = total("cache_creation_input_tokens") if agent == "claude" else None
    uncached = input_tokens
    if agent == "codex":
        uncached = input_tokens - cached if input_tokens is not None and cached is not None else None
        if uncached is not None and uncached < 0:
            uncached = None
    return {
        "input_tokens": input_tokens,
        "output_tokens": total("output_tokens"),
        "input_uncached_tokens": uncached,
        "cache_read_input_tokens": cached,
        "cache_creation_input_tokens": written,
        "input_tokens_include_cache": agent == "codex",
        "raw": raw,
    }


def _parse_codex(stdout: str, final_text: str) -> dict:
    events, malformed = [], False
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = _load_json(line)
        except ValueError:
            malformed = True
            continue
        if isinstance(event, dict):
            events.append(event)
        else:
            malformed = True
    messages = [event["item"].get("text", "") for event in events
                if event.get("type") == "item.completed"
                and isinstance(event.get("item"), dict)
                and event["item"].get("type") == "agent_message"]
    failures = [event for event in events if event.get("type") == "turn.failed"]
    completed = [event for event in events if event.get("type") == "turn.completed"]
    raw_usage = [event["usage"] for event in completed if isinstance(event.get("usage"), dict)]
    models = []
    for event in events:
        for candidate in (event.get("model"), (event.get("payload") or {}).get("model")
                          if isinstance(event.get("payload"), dict) else None):
            if isinstance(candidate, str) and candidate and candidate not in models:
                models.append(candidate)
    text = final_text or (messages[-1] if messages else "")
    errors = []
    if malformed:
        errors.append("malformed Codex JSONL output")
    if failures:
        errors.append("Codex turn.failed: " + json.dumps(failures, ensure_ascii=False))
    if not completed:
        errors.append("missing Codex turn.completed event")
    if not text.strip():
        errors.append("empty final response")
    # If one completed turn omits usage, do not present a partial sum as complete.
    if len(raw_usage) != len(completed):
        raw_usage += [{}]
    return {"text": text, "usage": _usage(raw_usage, "codex"),
            "resolved_model": models[0] if len(models) == 1 else None,
            "observed_models": models, "errors": errors,
            "session_id": next((e.get("thread_id") for e in events
                                if e.get("type") == "thread.started"), None),
            "total_cost_usd": None}


def _parse_claude(stdout: str) -> dict:
    errors = []
    try:
        payload = _load_json(stdout)
        if not isinstance(payload, dict):
            raise ValueError("expected JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        payload = {}
        errors.append(f"malformed Claude JSON output: {exc}")
    if payload.get("is_error"):
        errors.append("Claude reported is_error")
    subtype = payload.get("subtype")
    if subtype and subtype != "success":
        errors.append(f"Claude result subtype: {subtype}")
    text = payload.get("result")
    if not isinstance(text, str):
        text = ""
    if not text.strip():
        errors.append("empty final response")
    models = list(payload.get("modelUsage", {})) if isinstance(payload.get("modelUsage"), dict) else []
    model = payload.get("model")
    if isinstance(model, str) and model and model not in models:
        models.append(model)
    raw_usage = [payload["usage"]] if isinstance(payload.get("usage"), dict) else []
    cost = payload.get("total_cost_usd")
    if type(cost) not in (int, float) or not 0 <= cost < float("inf"):
        cost = None
    return {"text": text, "usage": _usage(raw_usage, "claude"),
            "resolved_model": models[0] if len(models) == 1 else None,
            "observed_models": models, "errors": errors,
            "session_id": payload.get("session_id"), "total_cost_usd": cost,
            "model_usage": payload.get("modelUsage")}


def _validate_extra_args(agent: str, values: list[str]) -> list[str]:
    """Allow provider/budget selection, never overrides of the pinned invocation."""
    allowed = {"codex": {"--profile", "-p", "--config", "-c"},
               "claude": {"--max-budget-usd"}}[agent]
    config_keys = {"model_provider", "model_context_window", "model_max_output_tokens",
                   "model_auto_compact_token_limit", "service_tier"}
    result = []
    if len(values) % 2:
        raise ValueError("extra_args must contain supported flag/value pairs")
    for flag, value in zip(values[::2], values[1::2]):
        if flag not in allowed or not isinstance(value, str) or not value or value.startswith("-"):
            raise ValueError(f"unsupported extra_args option: {flag!r}")
        if flag in {"-c", "--config"}:
            key, separator, _ = value.partition("=")
            if not separator or key.strip() not in config_keys:
                raise ValueError(f"unsupported Codex config override: {key!r}")
        if flag == "--max-budget-usd":
            try:
                valid = 0 < float(value) < float("inf")
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("--max-budget-usd must be finite and positive")
        result += [flag, value]
    return result


class AgentBackend:
    """One fresh, fully logged CLI process per call, without silent retries.

    ``usage`` preserves the provider's accounting convention. In particular,
    Claude input_tokens excludes cache reads/writes; Codex input_tokens includes
    cached input. A null resolved_model means the CLI did not report one, not a
    successful verification of the requested model. Pin provider snapshots in the
    campaign config and audit observed_models when the CLI exposes them.
    """

    def __init__(self, agent: str, model: str, effort: str | None = None,
                 timeout: int = 2400, extra_args: list[str] | None = None):
        if agent not in {"codex", "claude"}:
            raise ValueError("agent must be codex or claude")
        if not isinstance(model, str) or not model.strip() or model != model.strip():
            raise ValueError("an explicit model identifier is required")
        if effort not in {None, "none", "minimal", "low", "medium", "high", "xhigh", "max"}:
            raise ValueError("unsupported reasoning effort")
        if agent == "claude" and effort in {"none", "minimal"}:
            raise ValueError("Claude CLI does not support none/minimal effort")
        if type(timeout) is not int or timeout <= 0:
            raise ValueError("timeout must be a positive integer")
        self.agent, self.model, self.effort, self.timeout = agent, model, effort, timeout
        self.extra_args = _validate_extra_args(agent, list(extra_args or []))
        self._cli_version = None
        self._version_checked = False

    def _version(self):
        if not self._version_checked:
            try:
                result = subprocess.run([self.agent, "--version"], capture_output=True,
                                        text=True, timeout=15, check=False)
                if result.returncode == 0:
                    self._cli_version = result.stdout.strip() or None
            except (OSError, subprocess.TimeoutExpired):
                pass
            self._version_checked = True
        return self._cli_version

    def command(self, workspace: Path, final_path: Path) -> list[str]:
        if self.agent == "codex":
            cmd = ["codex", "exec", *self.extra_args, "--cd", str(workspace),
                   "--sandbox", "workspace-write", "--skip-git-repo-check", "--json",
                   "--ephemeral", "--disable", "memories",
                   "--output-last-message", str(final_path), "--model", self.model]
            if self.effort:
                cmd += ["-c", "model_reasoning_effort=" + json.dumps(self.effort)]
            return cmd + ["-"]
        cmd = ["claude", "-p", *self.extra_args, "--output-format", "json",
               "--no-session-persistence", "--setting-sources", "project", "--disable-slash-commands",
               "--permission-mode", "bypassPermissions", "--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        return cmd

    def run(self, prompt: str, workspace: Path, output_dir: Path) -> dict:
        workspace, output_dir = Path(workspace).resolve(), Path(output_dir).resolve()
        if not workspace.is_dir():
            raise ValueError(f"workspace does not exist: {workspace}")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be nonempty text")
        output_dir.mkdir(parents=True, exist_ok=True)
        if any(output_dir.iterdir()):
            raise ValueError(f"output_dir must be empty to preserve prior calls: {output_dir}")
        prompt_path = output_dir / "prompt.txt"
        stdout_path, stderr_path = output_dir / "stdout.jsonl", output_dir / "stderr.txt"
        final_path = output_dir / "final.txt"
        prompt_path.write_text(prompt, encoding="utf-8")
        cmd = self.command(workspace, final_path)
        # Strip session identity, while preserving provider/auth variables such
        # as CLAUDE_CODE_OAUTH_TOKEN and CLAUDE_CODE_USE_BEDROCK.
        nested_session_keys = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID",
                               "CODEX_THREAD_ID", "CODEX_TURN_ID"}
        env = {key: value for key, value in os.environ.items() if key not in nested_session_keys}
        cli_version = self._version()
        started_at, started = _now(), time.monotonic()
        status, returncode, execution_error = "ok", None, None
        with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
            try:
                process = subprocess.Popen(cmd, cwd=workspace, env=env, stdin=subprocess.PIPE,
                                           stdout=stdout, stderr=stderr, text=True,
                                           start_new_session=True)
                try:
                    process.communicate(input=prompt, timeout=self.timeout)
                except subprocess.TimeoutExpired:
                    status, execution_error = "timeout", f"timeout after {self.timeout}s"
                    # Descendant shell/tool processes otherwise survive Popen.kill().
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.communicate()
                returncode = process.returncode
                if status != "timeout" and returncode != 0:
                    status, execution_error = "error", f"agent exited with code {returncode}"
            except OSError as exc:
                status, execution_error = "error", str(exc)
        duration = time.monotonic() - started
        stdout_text = stdout_path.read_text(encoding="utf-8", errors="replace")
        final_text = final_path.read_text(encoding="utf-8", errors="replace") if final_path.exists() else ""
        parsed = _parse_codex(stdout_text, final_text) if self.agent == "codex" else _parse_claude(stdout_text)
        if parsed["errors"] and status == "ok":
            status = "error"
        final_path.write_text(parsed["text"], encoding="utf-8")
        record = {**parsed, "status": status, "agent": self.agent,
                  "requested_model": self.model, "requested_effort": self.effort,
                  "model_identity_reported": parsed["resolved_model"] is not None,
                  "cli_version": cli_version, "command": cmd, "returncode": returncode,
                  "execution_error": execution_error, "started_at": started_at,
                  "finished_at": _now(), "duration_seconds": duration,
                  "prompt_path": str(prompt_path), "stdout_path": str(stdout_path),
                  "stderr_path": str(stderr_path), "final_path": str(final_path)}
        (output_dir / "call.json").write_text(json.dumps(record, ensure_ascii=False, indent=2,
                                                       allow_nan=False) + "\n", encoding="utf-8")
        return record
