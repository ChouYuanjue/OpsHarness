- 包含所有阶段的full amortized token开销（从整个实验实际数据算出）：373.8k tokens/incident
- 包含所有阶段的full amortized latency 开销（从整个实验实际数据算出）：397.3s /incident
- 包含所有阶段的full amortized monetary 开销（从整个实验实际数据算出）：$0.7552 /incident

- 诊断阶段 tokens/incident：106k tokens
- 端到端一次query 诊断延时： 325s
- 一次setup：0.82M tokens and 412s
- setup频率：平均121次诊断 触发一次setup
- evolve： 0.75M tokens and 184s for evolution
- evolve频率：平均10次诊断触发一次evolve
- verify： 1.55M tokens and 421s
- verify频率：平均10次诊断触发1.2次verify

| Backbone            | Monetary cost（USD/case） |
| ------------------- | ------------------------- |
| GPT-5.5             | **$1.8348**               |
| Claude Sonnet 4.6   | **$0.9174**               |
| GLM-5.2（BigModel） | **$0.2514**               |
| DeepSeek-V4-Flash   | **$0.0171**               |

