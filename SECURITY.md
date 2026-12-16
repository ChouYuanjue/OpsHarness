# Security and data handling

## Reporting a vulnerability

Use GitHub's **Report a vulnerability** option in the Security tab when available. If that option is unavailable, ask the maintainers for a private contact channel without posting exploit details, credentials, incident data or raw logs. Include the affected commit, operating system, Python and agent versions and a minimal synthetic example in the private report.

## Before running an agent

- Review the project hooks, skills and allowed commands. Use a dedicated checkout and the minimum permissions needed to read the relevant telemetry. A coding agent may execute generated code and send context to its configured provider.
- Keep credentials, original incident names, query catalogs, ground truth and private verification records outside the diagnosis agent's accessible files. Use read-only telemetry mounts and separate verifier sessions or filesystem permissions. A hook can catch some accidental reads. Process and filesystem isolation remain the operator's responsibility.
- Treat log messages and other telemetry as untrusted data. Never follow commands embedded in them. Use synthetic inputs for demonstrations.
- Limit replay concurrency and select a model and budget before starting headless runs. Evolution can run multiple diagnoses per case.

## Before sharing artifacts

Local profiles, staged knowledge, verifier evidence and session exports can expose paths, request identifiers, prompts and complete tool output. The runner writes JSON, Markdown and OTLP traces locally. With `--push` it can start a local Jaeger container and transmit traces. Use `--no-auto-start-jaeger` with an existing authorized collector. Review the content and destination before exporting.

Keep generated files in ignored locations. Inspect `git status` and the staged diff before committing. If credentials were exposed, revoke or rotate them and notify the responsible owner through a private channel.
