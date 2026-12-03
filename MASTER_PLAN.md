# Smart Rebalancing and Routing of Shared Scooters

## Team launch

1. Follow [AGENTS.md](AGENTS.md) and assign one person to each developer role.
2. Use [the Stage 1 contracts](docs/contracts.md) and shared Python types on the integration base. The project owner selected this starting version so feature work can begin. Record proposed amendments as they arise.
3. Give each developer their [standalone prompt](prompts/README.md). Stages 2–6 may start together once Stage 1 passes. Use fixture data and test doubles for dependencies that are still in development.
4. Track decisions, merge readiness, test evidence, and blockers in the [progress log](PROGRESS_LOG.md).

## Schedule and dependencies

| Stage | Owner | Start condition and work | Exit evidence |
|---|---|---|---|
| 0. Benchmark analysis | Developer 1 with Developer 5 | Read the lecture, rules, manifest, evaluator, saved results, and control cases. | Verified input/output contract, baseline, and evaluation limits. Completed in the benchmark review. |
| 1. Architecture and contracts | Developer 1, project owner approves | After Stage 0. Agree types, ownership, fixtures, error semantics, entry points, and units. Set up Python, local `.venv`, requirements, pytest, and ignore rules. | Approved contracts, importable shared types and fixture, clean local smoke run on the integration base. |
| 2. Models, graph, JSON adapter | Developer 1 | After Stage 1. Build on frozen types and test with real archive cases. | Directed graph and validated loading. Explicit solution serializer tested on a fixture. |
| 3. Routing | Developer 2 | After Stage 1. Test independently with in-memory directed graphs. | Dijkstra and A* pass cost, path, closure, and reachability tests. |
| 4. Allocation | Developer 3 | After Stage 1. Develop with a routing double, then verify against Stage 3. | Greedy produces deterministic, feasible stop assignments and reports unresolved demand. |
| 5. Simulation | Developer 4 | After Stage 1. Develop with router and allocator doubles. Integrate with Stages 2–4 as they land. | Deterministic execution, paths per visited stop, injected-closure test and trace. |
| 6. Runner and dashboard | Developer 5 | After Stage 1. Write runner and UI in parallel using saved evaluator reports and a simulation double. | Explicit-mode gate, manifest runner and result display. Use the complete pipeline once Stages 2–5 land. |
| 7. Integration and defense | All five. Developer 1 coordinates merges, Developer 5 runs acceptance | After feature reviews. Integrate core and routing first, then allocation, simulation, and the runner/dashboard. Start fixture checks at each merge. | Control cases, all-manifest report, live demo, presentation rehearsal and a short handoff from each owner. |

During Stage 1, Developers 2–5 can sketch tests and acceptance examples independently. After the contract freeze, the only hard implementation dependencies are for end-to-end verification. Merge through local integration branch `develop` when Git is available. If a reviewed feature merge request changes a shared type, record affected roles and agree the amendment before merging. Reserve `main` for the reviewed, stable demo.

## Benchmark contract and scoring

- The archive root is `benchmarks_v2/`. Read `manifest.json` for 1,000 case files and their SHA-256 values. There are 331 easy, 330 medium, 330 hard and nine control cases. The standard library evaluator is `benchmark.py`, saved solutions are under `results/solutions/`, and control answers are under `reference/`.
- The v2 weekday case uses a weighted directed graph. IDs for graph nodes, edges, stations, and trucks serve different purposes. Edges have physical distance in km and travel minutes by period. Season or calendar changes are outside the weekday model. The fixed periods are morning 07:00–10:00, daytime 10:00–17:00, evening 17:00–22:00 and night 22:00–07:00. Scenario deadlines are relative minutes within those windows.
- The evaluator replays all vans in timestamp order. Check available stock and load, give effect to drop before pickup, cap load at ten, and preserve total stock including cargo. At equal timestamps, mirror the evaluator's truck-ID order and apply closures before new edge entries. An in-flight truck finishes the current edge. Stops are instantaneous. The solution format carries roads and stop actions with no explicit waiting action or base return.
- The team gate requires `edge_ids` for every submitted stop. The evaluator itself allows omission and will find the fastest available path for such a leg. It rejects a supplied route that enters a closed edge and accepts valid paths with foreknown closures. Use the project simulator to demonstrate online A* with only events already revealed.
- Use `python <benchmark_dir>/benchmark.py evaluate <case.json> <solution.json>` from the local environment. A successful process can return an incomplete result. A team pass also requires `complete: true`, `unmet_target: 0`, and the team explicit-path gate. Avoid the default `run` output location inside the archive. Keep artifacts under project-generated output.
- The official baseline takes largest deficits first, chooses a source and truck by earliest next delivery, and uses km per scooter as its next criterion. Its stop-plan estimates use time-first routing on the open graph. During baseline evaluation the evaluator supplies the actual paths and responds to closures. The previous read-only replay verified 1,000 complete greedy plans, nine control answers, 103 cases with automatic baseline reroutes, and one complete no-op on an already balanced case.
- For a paired explicit replay, use each baseline visit's cumulative `edges_traversed` to slice its truck's traced `edge_ids`. Keep the result labelled “official Greedy + evaluator routing, explicit replay.” The previously verified 1,000 paired replays preserved completion, distance, and makespan. Team rerouting counts come from the team's trace. Keep automatic stop-only runs separate. Report complete cases, failures, and unmet demand for the full manifest. Compare km and makespan on cases where both methods completed. Use no combined score unless agreed in advance.

## Implementation priorities

1. Get one real case through loader → Greedy using Dijkstra costs → simulation → explicit export → official evaluator.
2. Cover the nine controls as evaluator regression fixtures. The project's own valid plans may have different scores. Match the benchmark's reference scores when replaying its fixed reference plans.
3. Demonstrate A* independently. Inject a closure while a truck is in flight, finish the active edge, then show the replacement path from the next node. Add an unreachable case that reports unfinished work.
4. Expand to the full 1,000-case manifest and retain the result table. Investigate incomplete results and benchmark errors before tuning the cost function.
5. Add dashboard polish or weighted Greedy only after the MVP passes. Keep period weights, live road closures, explicit paths, and both metrics in the MVP.

## Submission and defense

| Course deadline | Work |
|---|---|
| 2 December 2026, 19:00 | Submit the combined team allocation PDF to Telegram. Include the team name and five IU email addresses. |
| 3 December 2026, 08:50 | A designated member submits `TeamName.PDF` to Moodle. Include individual contributions, algorithm explanations, benchmark results, pros and cons, future work, the GitLab link and any confirmed functionality used from other teams. |
| 3 December 2026, 11:00 | Defenses start. Check the instructors' schedule and auditorium. Prepare a 10-minute defense plus five minutes of questions. Budget the demo for a complete explicit route and an injected closure. |

The team develops on GitHub. The lecture lists a private GitLab repository through the submission deadline and a GitLab link in the presentation. The team owner handles submission and publication. Make each developer able to explain their implementation and the full pipeline. Grading is 3% prototype and benchmark, 2% methodology, 2% individual contribution, 1% presentation, 1% pros and cons, 1% future work, and up to 1% bonus.

Sources are the lecture slides 15–25, the team context, `uniform_rules_for_everyone.txt`, and `benchmarks_v2.zip` (`README.md`, `benchmark.py`, `generate.py`, `test_benchmark.py`, the manifest and saved results).
