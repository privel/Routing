# Scooter Rebalancing and Routing

This project plans how vans pick up scooters from stations with a surplus and deliver them to stations below target. It uses cost-based greedy allocation, Dijkstra for initial routes, and A* to find a detour when a road closure blocks a van's route. The dashboard shows van movement, station inventory, and rerouting events.

## Setup

Use Python 3.12 or 3.13 and run the commands from the repository root on `main`. For the dashboard and benchmark, get `benchmarks_v2.zip` from the course materials.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` wherever the remaining commands say `python`.

**macOS or Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the dependencies in the virtual environment.

```sh
python -m pip install -r requirements.txt streamlit==1.68.0 plotly==7.2.0
```

Place the course ZIP in the repository root and extract it.

```sh
python -m zipfile -e benchmarks_v2.zip outputs/course
```

The commands below expect `outputs/course/benchmarks_v2` to contain `manifest.json`, `benchmark.py`, and `cases/`. If you already extracted the archive elsewhere, substitute that directory.

## Compile check and tests

The Python source runs directly. Use these commands to check compilation to bytecode and run the tests.

```sh
python -m compileall -q main.py src
python -m pytest -q
```

The tests run without the course archive.

## Run the dashboard

```sh
python -m streamlit run main.py --server.address 127.0.0.1 --server.port 8501 -- dashboard outputs/course/benchmarks_v2
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501). In the sidebar, choose **Project simulation** to run our planner or **Official Greedy replay** to view the course baseline. Move **Playback minute** to follow vans and inventory on the map. Use **Route sheets** to see stops and roads, **Allocation** for planned transfers, **Inventory** for final stock, and **Events** for closures and reroutes.

### Try a road closure

1. Select **edge_closure_during_traversal** in **Project simulation**. The scheduled closure happens after the van enters the road. It finishes the trip in **4 min**, covering **2 km** with **0 reroutes**.
2. Tick **Inject a road closure**, keep `X_D` and `D_X` selected, and set **Closure minute** to `1.0`. In **Events**, look for the reroute at minute 2. Playback shows the van taking `X_C` and `C_D`.
3. Check the final totals above the map. The detour takes **8 min** and covers **3.4 km**, with **1 reroute** and **0 unmet scooters**. Station `d` finishes with **150 scooters**.

## Run the benchmark

Start with one case. `--strict` makes incomplete runs return a failing exit status.

```sh
python main.py benchmark outputs/course/benchmarks_v2 --case edge_closure_during_traversal --output outputs/smoke --strict
```

Run every case in the course manifest with the following command.

```sh
python main.py benchmark outputs/course/benchmarks_v2 --output outputs/benchmark
```

| Output | What to check |
| --- | --- |
| `cases.csv` | Per-case status, unmet scooter count, distance in km, makespan in minutes, and reroute count. |
| `summary.json` | Completion totals and comparison on cases completed by both the project and the official baseline. |
| `<case_id>/project.json` | The exported route, with the road IDs actually driven for each stop. |
| `<case_id>/project_evaluation.json` | The official evaluator's report for the submitted route. |

The run writes results to the specified output directory. You can also replay the smoke-test solution with the official evaluator.

```sh
python main.py evaluate outputs/course/benchmarks_v2 outputs/course/benchmarks_v2/cases/edge_closure_during_traversal.json outputs/smoke/edge_closure_during_traversal/project.json
```

Expect `complete` to be `true`, `unmet_target` to be `0`, `distance_km` to be `2.0`, and `makespan_minutes` to be `4.0`.
