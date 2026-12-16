# Third-party notices

OpsHarness is distributed under the [MIT License](LICENSE). Third-party
components retain their respective copyright and license terms.

## Python dependencies

The [Python 3.11 dependency snapshot](licenses/dependencies-2026-12-07.txt)
and [license texts](THIRD_PARTY_LICENSES.txt) are preserved together for the
versions in the table below. The installation instructions in the
[README](README.md#installation) use compatible ranges. See the packages in
your own environment for the notices that apply to the installed versions.
The numerical supplement separately pins NumPy 2.1.3 and SciPy 1.15.3 in
[its requirements](results/revision/requirements.txt). Optional semantic
retrieval uses [Sentence Transformers](https://github.com/UKPLab/sentence-transformers)
(`>=2.2,<6`) and a separately obtained encoder. No encoder weights are included.

下表保留了 2026-12-07 在 Python 3.11 环境下的依赖清单及当时的引入方式。
完整许可证见 [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt)。
当前环境的依赖范围见 [pyproject.toml](pyproject.toml)。

| 组件 | 版本 | 引入方式 | 许可证 | 上游地址 |
| --- | --- | --- | --- | --- |
| cloudpickle | 3.1.3 | 传递依赖（joblib） | BSD-3-Clause | https://github.com/cloudpipe/cloudpickle |
| coverage | 7.18.0 | 传递依赖（pytest-cov） | Apache-2.0 | https://coverage.readthedocs.io/en/7.18.0 |
| dtaidistance | 2.5.1 | 可选 full | Apache-2.0 | https://github.com/wannesm/dtaidistance |
| formulaic | 1.2.2 | 传递依赖（statsmodels） | MIT | https://github.com/matthewwardrop/formulaic |
| iniconfig | 2.3.1 | 传递依赖（pytest） | MIT | https://github.com/pytest-dev/iniconfig |
| interface_meta | 2.0.1 | 传递依赖（formulaic） | MIT | https://github.com/matthewwardrop/interface_meta |
| joblib | 1.6.0 | 传递依赖（scikit-learn） | BSD-3-Clause | https://joblib.readthedocs.io |
| narwhals | 2.30.0 | 传递依赖（pandas / scikit-learn / formulaic） | MIT | https://github.com/narwhals-dev/narwhals |
| numpy | 2.4.6 | 运行时（必需） | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org |
| packaging | 26.4 | 传递依赖（patsy / statsmodels / pytest） | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pandas | 3.1.2 | 运行时（必需） | BSD-3-Clause | https://pandas.pydata.org |
| patsy | 1.0.3 | 传递依赖（statsmodels） | BSD License | https://github.com/pydata/patsy |
| pluggy | 1.7.0 | 传递依赖（pytest / pytest-cov） | MIT License | https://github.com/pytest-dev/pluggy |
| Pygments | 2.21.0 | 传递依赖（pytest） | BSD-2-Clause | https://pygments.org |
| pytest | 9.2.0 | 开发测试 dev | MIT | https://docs.pytest.org/en/latest/ |
| pytest-cov | 7.1.0 | 开发测试 dev | MIT | https://pytest-cov.readthedocs.io/ |
| python-dateutil | 4.0.0 | 传递依赖（pandas） | BSD-3-Clause | https://github.com/dateutil/dateutil |
| PyYAML | 6.0.4 | 可选 full | MIT License | https://pyyaml.org/wiki/PyYAMLDocumentation |
| scikit-learn | 1.9.1 | 运行时（必需） | BSD-3-Clause | https://scikit-learn.org |
| scipy | 1.17.1 | 运行时（必需） | BSD License | https://scipy.org/ |
| statsmodels | 0.15.0 | 可选 full | BSD-3-Clause | https://www.statsmodels.org |
| threadpoolctl | 3.8.0 | 传递依赖（scikit-learn） | BSD-3-Clause | https://github.com/joblib/threadpoolctl |
| typing_extensions | 4.16.0 | 传递依赖（formulaic） | PSF-2.0 | https://typing-extensions.readthedocs.io/ |
| tzdata | 2026.6 | 传递依赖（python-dateutil） | Apache-2.0 | https://github.com/python/tzdata |
| wrapt | 2.5.2 | 传递依赖（formulaic） | BSD-2-Clause | https://github.com/GrahamDumpleton/wrapt |

## Scoring and algorithm cards

The [scoring core](evolve/standard_eval/) follows TestOpsHarness. The [package documentation](evolve/standard_eval/__init__.py)
identifies the upstream revision and the two shared evaluation modules. The algorithm cards
describe methods for an agent to implement on local telemetry. They draw on
prior RCA work including rca-algo and OpenRCA-Operator. Benchmark data are
obtained separately from the [original distributions](docs/datasets.md).

## ExpeL-RCA

`baselines/expel.py` adapts the experience comparison, successful-trial extraction,
rule parsing/maintenance, and experience selection mechanisms from
[LeapLabTHU/ExpeL](https://github.com/LeapLabTHU/ExpeL), commit
`e41ec9a24823e7b560c561ab191441b56d9bcefc`.

Upstream authors: Andrew Zhao, Daniel Huang, Quentin Xu, Matthieu Lin, Yong-Jin Liu,
and Gao Huang. The upstream source is distributed under Apache License 2.0; its
license is retained verbatim in [licenses/ExpeL-LICENSE](licenses/ExpeL-LICENSE).
The adaptation is modified code: RCA tasks and supplied evaluated trajectories
replace the original benchmark environments, a coding-agent callback replaces direct
model API calls, and the controller provides incremental history, isolation and
auditing. In state version 2, contrastive extraction deliberately extends upstream's
same-task grouping to `(dataset, system, incident_id)`, including trajectories from
different queries and release batches of one RCA incident. Each query's task and
trajectory identity are preserved; these are not presented as identical-task
reruns. Successful-trial batches and retrieval remain per query.
[The baseline guide](docs/baselines.md) and [source header](baselines/expel.py)
identify preserved mechanisms and adaptations. No upstream benchmark data or model weights are bundled.

Please cite Zhao et al., *ExpeL: LLM Agents Are Experiential Learners*, AAAI 2024,
DOI [10.1609/aaai.v38i17.29936](https://doi.org/10.1609/aaai.v38i17.29936), when using
the ExpeL-RCA baseline.
