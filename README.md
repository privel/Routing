# Scooter rebalancing hackathon

Start from the shared integration branch `develop`. Read [AGENTS.md](AGENTS.md), the [master plan](MASTER_PLAN.md), and the [shared contracts](docs/contracts.md).

## Team assignments

| Owner | Branch | Task |
|---|---|---|
| Developer 1 | `feature/core-graph` | [Core models, graph and benchmark adapter](prompts/03_developer_1_core.md), integrated into the starting base |
| Developer 2 | `feature/routing` | [Dijkstra and A*](prompts/04_developer_2_routing.md) |
| Developer 3 | `feature/greedy-allocation` | [Cost-Based Greedy](prompts/05_developer_3_allocation.md) |
| Developer 4 | `feature/simulation` | [Simulation and dynamic replanning](prompts/06_developer_4_simulation.md) |
| Developer 5 | `feature/dashboard-benchmark` | [Benchmark evaluation and dashboard](prompts/07_developer_5_dashboard.md) |

Use the assigned prompt with an agent opened in the repository. Create the listed feature branch from `develop`. Open a pull request against `develop` when the assigned tests pass.

## Run the core tests on Windows

Run the following from the repository root with Python 3.12 installed.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Get `benchmarks_v2.zip` and `uniform_rules_for_everyone.txt` from the shared course materials. See the [Stage 1 handoff](docs/stage1-review.md) for a read-only check against the official evaluator.
