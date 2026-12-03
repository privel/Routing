# Stage 1 handoff

Start with [contracts.md](contracts.md) on the shared integration branch. The project owner authorized this version. Use the points below if an integration issue requires a follow-up.

| Owner | Integration point |
|---|---|
| Developer 1 — Core | The proposed `src` package layout, integer inventory, separate node/station/road IDs, and how the graph distinguishes an isolated node from an unknown node. Check membership with Graph.nodes. |
| Developer 2 — Routing | Same-node, unknown-node and unreachable behavior. Confirm deterministic ties and the default route objective in minutes. |
| Developer 3 — Allocation | Confirm the fields in `PlanningInput` and the route objective used for candidate estimates. Suggested default: estimate the time-first path the simulator will execute, then rank feasible transfers by that path's km per scooter. |
| Developer 4 — Simulation | Confirm the event clock, ordering of same-minute departures, active-edge completion, and the fields needed to carry explicit paths and incomplete execution into export. |
| Developer 5 — Evaluation and UI | Confirm the runner command and reporting columns. Decide how the composition root will pass the allocation plan to the UI alongside the simulation result. |

## Official evaluator smoke check

[Fixture solution](../tests/fixtures/edge_submitted_detour.solution.json) is based on the published control answer. Its first stop explicitly uses an empty edge list. Use the original `benchmarks_v2/cases/edge_submitted_detour.json` as input. Run from the repository root with the official benchmark extracted to a directory of your choice.

```powershell
$benchmarkDir = 'C:/path/to/benchmarks_v2'
.\.venv\Scripts\python.exe "$benchmarkDir/benchmark.py" evaluate "$benchmarkDir/cases/edge_submitted_detour.json" tests/fixtures/edge_submitted_detour.solution.json
```

Expected fields are `complete: true`, `unmet_target: 0`, `distance_km: 3.4`, and `makespan_minutes: 8.0`. Use a numeric tolerance for distance. This smoke check exercises the supplied evaluator and the fixture. The app integration smoke test is a separate Stage 1 deliverable.

## Approval status

The starting version is approved by the project owner. Use develop as the integration base. Record follow-up decisions in [the progress log](../PROGRESS_LOG.md).
