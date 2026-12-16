# Contributing to OpsHarness

For a reproducible bug report, include the commit, Python and agent versions, a minimal synthetic input, the command and the expected and observed behavior. See [security and data handling](SECURITY.md) before sharing any files.

## Development checks

From a source checkout with Python 3.11 or newer, activate a virtual environment and run the following commands.

```bash
python -m pip install -r requirements.txt "pytest>=7"
python -m pytest -q
```

The test suite uses temporary directories, synthetic traces and mocked agent calls. It covers the six public benchmark bindings, scoring, rollout reconstruction, paired verification, rejection and promotion.

## Changes to diagnostic behavior

- For a new algorithm, describe the triggering evidence, required inputs, calculation, output contract, resource cost and a counterexample. Link the card from the appropriate category and [catalog](tools/MENU.md).
- Keep dataset layout and naming conventions in the relevant profile or L1 notes. Document how to check time units, missing sources and alternate layouts.
- Include a synthetic regression test with behavioral changes. For experimental claims, record the comparison protocol, cohort sizes, scoring rule and cost. Keep unrelated runs separate from the archived paper inputs.
- In a pull request, explain the motivation and the tests run. Identify third-party code and any applicable attribution. Leave out private configurations, trajectories, labels, model weights and dataset files.
