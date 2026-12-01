# Stage 1 shared contracts

Status: starting version accepted by the project owner. The implementation is in the Developer 1 modules. Shared types belong to Developer 1.

## Boundaries and ownership

| Owner | Implementation surface | Test surface |
|---|---|---|
| 1 — Core | `src/domain/{models,interfaces,graph}.py`, `src/infrastructure/benchmark_adapter.py`, root setup and shared fixture. Owns contract and progress-log updates. | `tests/core/`, `tests/fixtures/` |
| 2 — Routing | `src/domain/algorithms/{dijkstra,astar}.py` | `tests/routing/` |
| 3 — Allocation | `src/domain/algorithms/greedy.py`, `src/application/planner.py` | `tests/allocation/` |
| 4 — Simulation | `src/application/{simulation,events}.py` | `tests/simulation/` |
| 5 — Evaluation and UI | `src/application/metrics.py`, `src/infrastructure/benchmark_runner.py`, `src/presentation/`, `main.py` | `tests/integration/`, `tests/presentation/` |

Domain owns data and algorithms. Application owns orchestration, execution state and use cases. Infrastructure translates external files and invokes the official evaluator. Presentation consumes those services. The composition root in `main.py` wires implementations. Developers own focused tests and can use local doubles behind agreed interfaces. Share a small synthetic fixture and a reference to a read-only real case.

## Domain data and units

- Distances are km, times are finite minutes from simulation start, loads and station inventory are integer scooter counts. IDs remain opaque strings. Use `Period = Literal["morning", "daytime", "evening", "night"]` and `CostKind = Literal["minutes", "distance"]`. A fixed benchmark period selects one edge weight table per run.
- `Node(id, x_km=None, y_km=None)`, `Edge(id, from_node_id, to_node_id, distance_km, travel_minutes)`, `Station(id, node_id, available, target)`, `Truck(id, start_node_id, capacity, initial_load)`, `ClosureEvent(at_minute, edge_ids)`. Edge times map all four periods to positive weights. Store directed edges by ID and provide outgoing adjacency. Graph.nodes and Graph.edges are read-only ID mappings. An isolated node has empty outgoing adjacency. Coordinates are optional.
- `Scenario(id, difficulty, period, deadline_minutes, graph, stations, trucks, events)`. Snapshot state stores `minute`, closed edge IDs, stock by station, and observed trucks with their node or active traversal, load and ordered remaining stops. Keep future events in the simulation's input queue, outside router and online planner inputs.
- `Path(edge_ids: tuple[str, ...], minutes: float, distance_km: float)`. `StopIntent(station_id, pickup=0, drop=0)`. `AllocationPlan(stops_by_truck, unresolved_deficit_by_station)`. `ExecutedStop(intent, edge_ids, arrival_minute)` stores the actual incoming path. `Traversal(edge_id, depart_minute, arrive_minute)` records travel timing.
- `SimulationResult(executed_stops_by_truck, final_stock_by_station, final_load_by_truck, traversals_by_truck, pending_stops_by_truck, event_log, failure_reasons)`. Preserve valid partial diagnostics for unreachable cases. Keep traces in internal results and reports.

## Interfaces to freeze

```text
Graph.outgoing(node_id: str) -> Sequence[Edge]
Graph.edge(edge_id: str) -> Edge

Router.find_path(graph: Graph, source: str, target: str, *,
                 period: Period, closed_edge_ids: frozenset[str],
                 cost: CostKind = "minutes") -> Path | None

Allocator.allocate(scenario: PlanningInput, router: Router) -> AllocationPlan
Planner.plan(scenario: Scenario, router: Router, allocator: Allocator) -> AllocationPlan

Simulation.run(scenario: Scenario, plan: AllocationPlan, *,
               initial_router: Router, replanner: Router,
               events: Iterable[ClosureEvent] | None = None) -> SimulationResult

load_case(path: Path) -> Scenario
export_solution(result: SimulationResult) -> dict
run_evaluation(benchmark_dir: Path, case_path: Path, solution_path: Path) -> EvaluationReport
run_manifest(benchmark_dir: Path, output_dir: Path, *, solve: Solver) -> SuiteReport
collect_metrics(result: SimulationResult) -> SimulationMetrics
```

`PlanningInput` carries the graph, period, deadline, initial state and observed closures only. Initial planning begins at minute zero, and closures may first be learned through the simulator. Following a closure, Stage 5 replans the active leg with A*. The MVP retains the remaining stop order and reports infeasibility if a stop cannot be reached. Any later task reassignment must use the observed snapshot and preserve cargo and reservations. Keep such an extension behind team approval.

`events=None` replays the scenario calendar. An explicit iterable replaces that calendar for an injected test or demo. The event driver applies only events due at the current clock. An event closes both directions only if both IDs are listed. For same-minute event handling use the evaluator's 1e-9 minute tolerance. Complete an already entered edge at its scheduled time. Compute both metrics from executed traversals and visits.

A same-node router query returns an empty path with zero costs. A disconnected query returns `None`. Unknown input IDs, invalid benchmark data and malformed exports raise `ValueError` at the appropriate boundary. Expected infeasibility is carried in the application result. Use stable IDs to resolve ties. A valid submission may omit idle trucks. Unserved operations remain visible in reports and must count against team completeness.

## JSON boundaries and fixture

- Top-level case keys are `version`, `id`, `difficulty`, `period`, `day_type`, `deadline_minutes`, `synthetic`, `distance_model`, `nodes`, `edges`, `stations`, `trucks` and `events`. Generated cases may contain `seed` and stations may contain `kind`. Required inputs consumed by the evaluator use version 2, weekday, and weighted_graph. The manifest also needs case identity and classification for reporting. Preserve benchmark spellings at the adapter.
- JSON edges use `from`, `to`, `distance_km` and `travel_minutes`. Stops use `station_id`, optional integer `pickup`/`drop`, and team-required ordered `edge_ids`. Serialize only `{"routes": [{"truck_id": "...", "stops": [...]}]}`. Emit `[]` for a same-node stop. Put timing and diagnosis in reports, outside the evaluator payload.
- Use `edge_submitted_detour` as the first official evaluator fixture. Replay its fixed explicit control answer with `edge_ids: []` filled for the first stop. Expected complete, zero unmet, 3.4 km, 8 minutes. Use `edge_closure_at_junction` and `edge_closure_during_traversal` for event-order regression.
- Define `Solver` as the composition root's function from `Scenario` to `SimulationResult`. The runner loads and solves, gates full explicit paths and outcome status, exports, invokes the evaluator, and preserves diagnostics. The UI displays allocation plan, route sheets with travel times, and both metrics, plus simulation events. The composition root can pass the AllocationPlan separately when preparing the UI view.

## Stage 1 sign-off

The project owner authorized starting with the current contracts. Developer 1 records the integration base and smoke-test results in the progress log. Developer 5 owns the runner command and reporting columns. Send concrete amendments to the affected owners before implementation.
