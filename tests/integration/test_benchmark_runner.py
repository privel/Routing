import json
from pathlib import Path

import pytest

from src.domain.graph import Graph
from src.domain.models import Node, Scenario, SimulationResult, Station, StopIntent, Truck
from src.infrastructure import benchmark_runner as runner


def test_explicit_gate_distinguishes_empty_from_missing():
    stop = {"station_id": "s"}
    solution = {"routes": [{"truck_id": "t", "stops": [stop]}]}
    with pytest.raises(ValueError, match="explicit edge_ids"):
        runner.validate_explicit_solution(solution)
    stop["edge_ids"] = []
    runner.validate_explicit_solution(solution)
    stop["edge_ids"] = "road"
    with pytest.raises(ValueError, match="explicit edge_ids"):
        runner.validate_explicit_solution(solution)


def test_official_process_preserves_incomplete_status_and_stderr(tmp_path):
    script = tmp_path / "benchmark.py"
    script.write_text(
        "import json\n"
        "print(json.dumps(dict(complete=False, unmet_target=6, distance_km=0, "
        "makespan_minutes=0, reroute_count=0)))\n",
        encoding="utf-8",
    )
    report = runner.run_evaluation(tmp_path, Path("case.json"), Path("plan.json"))
    assert not report.complete
    assert report.unmet_target == 6

    script.write_text("raise SystemExit('invalid edge')\n", encoding="utf-8")
    with pytest.raises(ValueError, match="exited with code 1: invalid edge"):
        runner.run_evaluation(tmp_path, Path("case.json"), Path("plan.json"))


def test_baseline_splits_each_leg_using_cumulative_trace():
    solution = {"routes": [{"truck_id": "t", "stops": [
        {"station_id": "a", "pickup": 4}, {"station_id": "b", "drop": 4},
        {"station_id": "c"},
    ]}]}
    visits = [
        {"station_id": "a", "pickup": 4, "drop": 0, "edges_traversed": 0},
        {"station_id": "b", "pickup": 0, "drop": 4, "edges_traversed": 2},
        {"station_id": "c", "pickup": 0, "drop": 0, "edges_traversed": 3},
    ]
    report = runner.EvaluationReport(True, 0, 3, 10, 1, {
        "routes": [{"truck_id": "t", "edge_ids": ["one", "two", "three"], "visits": visits}]
    })
    replay = runner.materialize_baseline(solution, report)
    assert [stop["edge_ids"] for stop in replay["routes"][0]["stops"]] == [
        [], ["one", "two"], ["three"],
    ]
    assert "edge_ids" not in solution["routes"][0]["stops"][0]


def test_manifest_orders_cases_and_pairs_only_successful_explicit_runs(tmp_path, monkeypatch):
    archive = tmp_path / "benchmarks"
    archive.mkdir()
    entries = [
        {"id": case, "file": f"{case}.json", "difficulty": "edge", "period": "morning"}
        for case in ("z", "a")
    ]
    (archive / "manifest.json").write_text(json.dumps({"cases": entries}), encoding="utf-8")
    saved = archive / "results" / "solutions"
    saved.mkdir(parents=True)
    for entry in entries:
        (saved / f"{entry['id']}.greedy.json").write_text('{"routes": []}', encoding="utf-8")

    def scenario(path):
        return Scenario(path.stem, "edge", "morning", 10, Graph([Node("n")], []),
                        {"s": Station("s", "n", 1, 1)}, {"t": Truck("t", "n", 10, 0)}, ())

    def solve(case):
        pending = {"t": (StopIntent("s"),)} if case.id == "z" else {}
        return SimulationResult({}, {"s": 1}, {"t": 0}, {}, pending, (), ())

    def evaluate(_archive, _case, solution):
        km = 2 if solution.stem == "project" else 3
        return runner.EvaluationReport(True, 0, km, 10, 0, {"routes": []})

    monkeypatch.setattr(runner, "load_case", scenario)
    monkeypatch.setattr(runner, "run_evaluation", evaluate)
    output = tmp_path / "output"
    suite = runner.run_manifest(archive, output, solve=solve)
    assert [(row.case_id, row.method, row.status) for row in suite.rows] == [
        ("a", runner.PROJECT, "complete"),
        ("a", runner.BASELINE_AUTO, "complete"),
        ("a", runner.BASELINE, "complete"),
        ("z", runner.PROJECT, "incomplete"),
        ("z", runner.BASELINE_AUTO, "complete"),
        ("z", runner.BASELINE, "complete"),
    ]
    paired = suite.summary["matched_complete"]
    assert paired["cases"] == 1
    assert paired["distance_km"]["mean_delta_project_minus_baseline"] == -1
    assert (output / "cases.csv").is_file()
    assert "pending stops" in (output / "z" / "project_trace.json").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="outside"):
        runner.run_manifest(archive, archive / "output", solve=solve)
