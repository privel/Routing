# Technical demo handoff for Oleg

Use the reviewed demo branch or its merge into develop. Run these commands from the repository root with the course archive available locally. On Windows PowerShell use the following commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt streamlit==1.68.0 plotly==7.2.0
.\.venv\Scripts\python.exe -m zipfile -e "$HOME\Downloads\benchmarks_v2.zip" outputs/demo
.\.venv\Scripts\python.exe -m streamlit run main.py --server.address 127.0.0.1 --server.port 8501 -- dashboard outputs/demo/benchmarks_v2
```

On Linux or macOS use the equivalent commands below. Adjust the archive path to match the download location.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt streamlit==1.68.0 plotly==7.2.0
.venv/bin/python -m zipfile -e "$HOME/Downloads/benchmarks_v2.zip" outputs/demo
.venv/bin/python -m streamlit run main.py --server.address 127.0.0.1 --server.port 8501 -- dashboard outputs/demo/benchmarks_v2
```

Open http://127.0.0.1:8501 and select **edge_closure_during_traversal** in **Project simulation**.

1. Open Inventory. Station a starts with 6, b with 0 and d with 144. The targets are 0, 0 and 150. At minute 0 van v0 immediately picks up all six scooters. The map shows current stock / target and current van load. The slider starts at the end of the run.
2. With the scheduled closure, Route sheets shows A → X → D. The van enters X_D at minute 2. At minute 3 the road closes while the van is already on it. It finishes at minute 4. Read the metrics above the map: 2 km, 4 min, zero unmet and zero reroutes.
3. Enable **Inject a road closure**, keep X_D and D_X selected, and set **Closure minute** to **1.0**. Open Events. At minute 1 the roads close while v0 is on A_X. At minute 2 it reaches X and takes X_C, C_D. Drag playback through minutes 1, 2, 5 and 8 to follow the van and the closed road.
4. At minute 8 the van unloads at d. Confirm stock 0, 0, 150 and empty cargo. The detour totals **3.4 km, 8 min, zero unmet and one reroute**. Metrics summarize the whole run at every slider position.

## Architecture slide for Emil

- Input adapter → domain graph. The JSON adapter validates stations, trucks and period-specific directed road weights.
- Planning → execution. The planner passes observed data to Cost-Based Greedy. Dijkstra supplies route costs. The simulator executes stops in time order and invokes A* at a junction when a closure blocks the remaining route.
- Execution → two outputs. The dashboard reads visits, traversals and events for playback. The solution exporter writes the actual incoming edge IDs at each stop for independent scoring by the official evaluator.
- Composition root: main.py connects the planner, allocator, two routers and simulator. The same project function serves the benchmark runner and interactive dashboard.

## Ilya's speaking notes

“Our input adapter turns the city file into a directed graph. Each road has a distance and a travel time for the selected period. Greedy chooses pickups and deliveries, using Dijkstra for routing costs. The simulator then moves the vans and records each road they actually enter. Watch van v0 carrying six scooters. When we move the closure to minute one, the van finishes its current road. At X, A-star finds a way through C. The delivery takes eight minutes and every station reaches its target. The map and the route sheets use the same execution trace, and we export the driven edges for the evaluator.”
