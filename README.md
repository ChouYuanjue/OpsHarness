# OpsHarness

**A self-evolving root cause analysis (RCA) plugin for OpenAI Codex and Claude Code**

[Quick start](#installation) · [Project website](https://opsharness.org/) · [Paper on arXiv](https://arxiv.org/abs/2608.25661) · [Components](#components) · [Self-evolution](#self-evolution) · [Repository layout](#repository-layout) · [Paper results](#paper-results) · [MIT license](LICENSE)

OpsHarness gives general-purpose coding agents the system knowledge, tools and workflows that site reliability engineers (SREs) use to investigate microservice incidents.

Give your agent a time window and a symptom. It writes and runs Python against your metrics, logs and traces to determine **when the problem started, which component failed first and how the impact spread**. You get ranked causes and the evidence behind each one.

OpsHarness supports **recursive self-improvement (RSI)**. The agent uses feedback from resolved incidents to propose better diagnostic checks. OpsHarness tests those changes against past cases before adding them to the system's playbook. The model weights stay fixed.

![OpsHarness gives a coding agent diagnostic skills, system knowledge, observability, verification and self-evolution.](figs/introduction.png)

## Installation

Clone the repository with Git to preserve the skill links. From the repository root, set up an environment with Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Start your [coding agent](docs/multi-agent.md) in the same directory.

- **Codex** — run `bash scripts/install.sh codex` to check the project links, then start `codex`.
- **Claude Code** — run `claude --plugin-dir .`. Use `/ops-harness:setup` for `$setup` and the same prefix for other skills.

### Investigate an incident

Give the agent access to your telemetry. Replace the path and time window in these prompts with your own.

```text
$setup /path/to/telemetry
$diagnose "2025-01-15 10:00 to 10:30 UTC. Checkout is slow. Where are requests spending their time?"
$observability
```

The [trajectory report](observability/README.md) in `observability/output/` shows the queries, their results and the time each step took. Reports can contain raw logs. [Review them before sharing](SECURITY.md).

## Components

| Component | What it adds to the agent | Skills |
| --- | --- | --- |
| System knowledge | Maps local files, time units, service aliases and topology to a [dataset profile](examples/README.md). | [`$setup`](skills/setup/SKILL.md) |
| Diagnostic toolkit | Offers 33 methods to locate the onset of an anomaly, extract evidence and rank causes. Teams can register their own methods. | [`$diagnose`](skills/diagnose/SKILL.md) · [`$register-tool`](skills/register-tool/SKILL.md) |
| Observability | Reconstructs the investigation from session events as JSON, Markdown and OpenTelemetry spans. | [`$observability`](skills/observability/SKILL.md) |
| Feedback | Compares completed diagnoses with confirmed causes and records accuracy and token use. | [`$evaluate`](skills/evaluate/SKILL.md) |
| Self-evolution | Proposes changes to the playbook, rules and tools, then tests them in isolation before adoption. | [`$evolve`](skills/evolve/SKILL.md) · [`$apply`](skills/apply/SKILL.md) · [`$verify`](skills/verify/SKILL.md) |

## Self-evolution

A slow checkout might spend most of its time waiting on inventory today and payments tomorrow. The reusable lesson is to **measure time spent waiting on each dependency before blaming checkout**. OpsHarness can turn that lesson into a check that future diagnoses run.

1. **Learn from feedback.** Use `$evaluate` to attach confirmed outcomes to completed investigations. The [evolver](agents/evolver.md) compares successful and failed diagnoses to find a useful change.
2. **Replay the source cases.** The evolver applies the change in an isolated copy. Compared with the original harness on the same cases, the update must improve Top-1 accuracy or reduce average token use.
3. **Check for regressions.** The [verifier](agents/verifier.md) tests the same update on a separate set of resolved incidents. Accuracy must hold or improve on both sets, and token use must stay within the [cost limits](evolve/README.md#the-two-gates-compare_batches). The evolver sees only the aggregate verdict from this second set.
4. **Update the harness.** If both checks pass, the verifier backs up the current knowledge and updates `configs/<dataset>/knowledge/L2/`. Otherwise, the live workflow stays unchanged. Later diagnoses use the accepted changes and supply feedback for the next round.

In a separate evaluation session, run `$evaluate` for each resolved diagnosis, then `$evolve` for the batch. Reserve other resolved incidents for the verifier. Keep their answers out of the diagnosis workspace.

```text
$evaluate <session-id> /path/to/confirmed-resolutions
$evolve "Improve the workflow using the last 10 evaluated diagnoses for this dataset."
```

## Repository layout

```text
OpsHarness/
├── AGENTS.md                 Shared instructions for the coding agent
├── CLAUDE.md                 Loads the shared instructions for Claude Code
├── .agents/skills/           Project-local skill links for Codex
├── .codex/                   Codex hook configuration
├── .codex-plugin/            Codex plugin manifest
├── .claude-plugin/           Claude Code plugin manifest
├── skills/                   Workflows for the eight skills above
├── agents/                   Evolver and verifier role definitions
├── tools/                    Diagnostic methods the agent implements on your data
│   ├── anomaly_time_detection/
│   ├── featurization/
│   └── rank_candidates/
├── configs/                  Schema templates and local dataset bindings
├── examples/                 Sample profiles and diagnostic procedures
├── hooks/                    Ground-truth access checks during diagnosis
├── observability/            Session parsing, reports and trace export
├── evolve/                   Feedback, staged edits, replay and promotion
├── evaluation/               Offline scoring and dataset split checks
├── baselines/                Reference methods for comparison
├── results/                  Paper results
├── scripts/                  Agent setup and telemetry preparation
├── docs/                     Agent, dataset and baseline guides
└── tests/                    Regression tests with synthetic data
```

## Paper results

**Final A@1 (%)** across the six OpenRCA and RCAEval systems, shown as mean ± sample standard deviation over five runs.

| Method | GPT-5.5 | Claude Sonnet 4.6 | GLM-5.2 | DeepSeek-V4 | Mean |
| :--- | ---: | ---: | ---: | ---: | ---: |
| RCA-Agent | 17.55 ± 2.50 | 15.91 ± 0.44 | 23.81 ± 2.60 | 13.25 ± 1.62 | 17.63 |
| mABC | 9.50 ± 1.11 | 4.92 ± 0.85 | 4.71 ± 1.02 | 3.60 ± 1.07 | 5.68 |
| Direct | 47.99 ± 4.19 | 28.46 ± 2.63 | 44.91 ± 2.50 | 18.90 ± 1.01 | 35.06 |
| ICL | 40.90 ± 2.91 | 32.13 ± 1.47 | 42.23 ± 3.21 | 28.63 ± 1.24 | 35.97 |
| OpsHarness (no-evolve) | 49.78 ± 5.09 | 36.41 ± 2.70 | 49.29 ± 3.74 | 33.32 ± 1.10 | 42.20 |
| Raw-history | 51.77 ± 3.88 | 43.17 ± 3.16 | 55.80 ± 3.31 | 40.22 ± 1.84 | 47.74 |
| Persistent-memory | 46.61 ± 2.30 | 36.75 ± 2.23 | 47.38 ± 3.08 | 34.90 ± 1.17 | 41.41 |
| ExpeL-RCA | 53.37 ± 4.87 | 41.86 ± 5.76 | 55.49 ± 2.94 | 40.87 ± 5.08 | 47.90 |
| **OpsHarness** | **64.41 ± 3.33** | **53.48 ± 2.65** | **63.05 ± 2.56** | **50.51 ± 2.50** | **57.86** |


## Citation

If you use OpsHarness in your research, please cite our paper:

```bibtex
@misc{huang2026generalagentsrcaexperts,
      title={From General Agents to RCA Experts: A Self-Evolving Harness for Root Cause Analysis},
      author={Haiyu Huang and Jiewei Lyu and Zhihan Jiang and Jinyang Liu and Xiao He and Tieying Zhang and Wu Xiang and Michael R. Lyu},
      year={2026},
      eprint={2608.25661},
      archivePrefix={arXiv},
      primaryClass={cs.SE},
      url={https://arxiv.org/abs/2608.25661},
}
```

Please also cite the original benchmark and baseline authors for any resources you use.

## License

OpsHarness is released under the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for dependency licenses and the ExpeL adaptation. Contributions are welcome through the [contribution guide](CONTRIBUTING.md).

