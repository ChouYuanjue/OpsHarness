# Paper results and numerical reproduction

This package contains the observations and analysis code for the OpsHarness
paper. The check uses the original numerical inputs and runs offline.

From the repository root (Python 3.11–3.13):

```sh
python3 -m pip install -r results/revision/requirements.txt
python3 results/revision/reproduce.py --check
```

The check verifies package hashes, rebuilds all tables in a temporary directory,
compares them with the distributed outputs, checks the CSV exports against their
source arrays, and verifies the principal revised results. To regenerate the
versioned tables in place, omit `--check`. The requirements pin the validated
NumPy 2.1.3 and SciPy 1.15.3 environment. This fixes the numerical implementations
used for the distributed interval and sensitivity calculations; comparison allows
only numerical roundoff differences.

| Evaluation | Supplied data | Results and calculation |
|---|---|---|
| Main study and three equal-history baselines | [3,240 run-level values](input/main-and-history-run-values.csv): 4 backbones × 9 methods × 6 systems × 3 metrics × 5 runs | [Cell means and SDs](tables/main-all-methods/cell_statistics.csv), [macro statistics](tables/main-all-methods/aggregate_statistics.csv), [paired comparisons](tables/main-all-methods/full_comparisons.csv); `code/analyze_new_baselines.py` |
| Original-method comparisons | Same main-study input, restricted to the six original methods | `tables/main-original-methods/`; `code/analyze_main_multirun.py` |
| Fault-family transfer | [288 A@1 counts](input/family-run-values.csv): 4 backbones × 4 methods × 2 benchmarks × 3 folds × 3 online repeats | [Pooled statistics](tables/family-disjoint/dataset_statistics.csv), [comparisons](tables/family-disjoint/dataset_comparisons.csv); `code/analyze_fault_family_disjoint.py` |
| Component ablations | [18 benchmark/variant means](input/ablation-reported-means.csv), each averaged over four backbones | [Benchmark and equal-benchmark means](tables/ablations/benchmark-and-mean.csv); `code/derive_additional_tables.py` |
| History-size sensitivity | [Two fixed-test curves](input/sample-efficiency-reported.csv), with explicit history-size units | [Benchmark-specific curves](tables/sample-efficiency/benchmark-specific-curves.csv); `code/derive_additional_tables.py` |
| Lifecycle cost | [Recorded aggregate costs](input/full%20cost.md), stage frequencies, settled USD by backbone | [Stage accounting](tables/lifecycle-cost/stage_breakdown.csv), [monetary breakdown](tables/lifecycle-cost/monetary_by_backbone.csv); `code/analyze_full_cost.py` |

The `input/*multi run.md` files are parser-compatible normalized source exports.
Every named metric array is preserved; the original unlabeled redundant column
and writing instructions are omitted. `context/original-record-hashes.json`
identifies the six original author records. Protocol confirmations and normalized
input hashes are in `input/*context.json` and `context/`. CSV `source_line` values
refer to the original records in `input/*run-values.csv` and to normalized files
in regenerated tables. `MANIFEST.sha256` covers the packaged files.

## How to read the statistics

**Main study.** Each of the five aligned run IDs resets setup/evolution or the
corresponding baseline state. Compute each system's A@1/A@3 from its supplied
count and denominator; `Avg` is the reported partial-credit score, not an average
of A@1 and A@3. Average the six systems within a run, then calculate the mean and
sample SD across the five macro values. The primary comparison uses paired
`t` intervals (4 degrees of freedom) and Holm correction over 12 A@1 comparisons
against the three new history baselines. The resulting Full macro A@1 values are
64.41 ± 3.33, 53.48 ± 2.65, 63.05 ± 2.56, and 50.51 ± 2.50% for GPT, Claude, GLM,
and DeepSeek. All 12 primary adjusted `p` values are below 0.05. Intervals are
pointwise, conditional on the fixed splits and aligned runs. Other weighting,
correction families, and sensitivity analyses are labeled in the output columns.
Backbones are fixed configurations, not independent run replicates.

**Recorded accounting units.** The revised manuscript's author-reported temporal
**testbed T** contains **121 queries from 104 incidents**. The recorded main-study
arrays use per-system denominators **11/28/30/18/18/18**, whose sum is **123**.
The numerical reproduction uses those recorded arrays and denominators unchanged.
Both source records are retained in the [accounting metadata](context/main-denominator-scope.json).

**Fault-family study.** Folds A/B/C exclude DELAY–LOSS, CPU–MEM, and DISK–SOCKET,
respectively, from adaptation and verification. OpenRCA test counts are
121/120/94; RCAEval counts are 90/90/90. These are query records. The three repeats
rerun online diagnosis with fixed adapted artifacts; they do not repeat evolution.
Pool correct counts across folds within a repeat (denominators 335 and 270), then
calculate variability across three repeats. Full's equal-backbone pooled A@1 is
45.07% for OpenRCA and 60.74% for RCAEval. Paired `t` intervals have 2 degrees of
freedom; the primary Holm family contains 24 comparisons. Zero-variance paired
contrasts have missing `t` intervals/`p` values and use `p=1` within correction.
Exact two-sided sign-flip tests have minimum `p=0.25` (three pairs), or `p=0.0625`
for the five-run main study; these are distinct from the parametric `t` tests.

**Ablations and history size.** Component results are descriptive benchmark means;
their equal-benchmark Full mean, 57.735%, comes from the separate ablation study.
No run SD or CI is inferred from these means. OpenRCA history sizes 0/18/36/54/72
are totals balanced across three systems (0/6/12/18/24 per system); RCAEval sizes
are per system. The curves therefore retain separate axes and fixed test sets.
OpenRCA plateaus at 54 total records, while RCAEval captures 96.34% of its observed
net gain at 54 per system. The reported 30-source/24-validation allocation belongs
to the RCAEval sensitivity protocol, distinct from the default ten-incident verification bed B protocol.

**Cost.** Recorded stage means and observed execution frequencies reproduce
373.8k tokens, USD 0.7552 settled cost, and 397.3 seconds of amortized stage duration
per accounting unit. Diagnosis latency is reported separately as 325 seconds;
397.3 seconds is not interactive response latency. Accounting includes setup,
evolution, both gates, baseline reruns, failures, rejected attempts, and retries,
as confirmed in the supplied context. Model costs are averaged with equal sample
counts; the accuracy alias `DeepSeek-V4` denotes `DeepSeek-V4-Flash`. Scenario CSVs
change accounting assumptions only and do not represent measured experiments.

## Verification scope

The supplied aggregates support independent verification of aggregation, repeated-run
statistics, component and history-size summaries, and lifecycle accounting.
Protocol metadata records the author-confirmed experiment design, including complete
main-study runs and fixed-state family-study repeats. The benchmark sources and
preparation workflow are described in the [dataset guide](../../docs/datasets.md).
The [synthetic examples](../../evaluation/examples/) illustrate inputs to the
selection and audit scripts. Numerical reproduction uses the supplied counts
and means and makes no model or API calls.
