# Operation — Container-vs-Node CPU isolation

**When to use:** a CPU spike is suspected and you must decide whether the fault is at the
**container** layer (`docker_*`) or the **node** layer (`os_*`).

**Idea:** a container CPU fault saturates exactly one container while every host node
stays flat; a node CPU fault moves the node's own CPU. Compare the two layers directly.

**Procedure / query shape:**
1. Container layer — `metric_container.csv`, metric `container_cpu_used`, per `docker_*`,
   over the anomaly window. Expect exactly one container to jump (e.g. ~1.6% → 90%+).
2. Node layer — `metric_node.csv`, metrics `CPU_util_pct` / `CPU_iowait_time` / `CPU_user_time`,
   per `os_*`, same window. For a container-level fault these stay ~flat (|Δ| ≤ ~1%).
3. Decide: one container spiking + all nodes flat ⟹ **container-level CPU fault** on that
   `docker_*`. A node's own CPU rising ⟹ node-level. Other containers may *drop* (they
   lose the saturated container's throughput) — that is propagation, not a second cause.

**Output:** the faulty layer + entity, with the per-entity Δ that justifies it.
