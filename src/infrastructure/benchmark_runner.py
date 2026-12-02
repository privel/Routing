"""Execute and compare project and official benchmark routes."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from math import isclose, isfinite
from pathlib import Path
from statistics import mean
from typing import Any

from src.application.metrics import collect_metrics
from src.domain.interfaces import Solver
from src.domain.models import Scenario
from src.infrastructure.benchmark_adapter import export_solution, load_case

PROJECT = "Project explicit routes"
BASELINE_AUTO = "Official Greedy + evaluator routing (automatic)"
BASELINE = "Official Greedy + evaluator routing (explicit replay)"


@dataclass(frozen=True)
class EvaluationReport:
    complete: bool
    unmet_target: int
    distance_km: float
    makespan_minutes: float
    reroute_count: int
    trace: dict[str, Any]


@dataclass(frozen=True)
class CaseReport:
    case_id: str
    difficulty: str
    period: str
    method: str
    status: str
    unmet_target: int | None = None
    distance_km: float | None = None
    makespan_minutes: float | None = None
    reroute_count: int | None = None
    error: str = ""


@dataclass(frozen=True)
class SuiteReport:
    case_count: int
    rows: tuple[CaseReport, ...]
    summary: dict[str, Any]


def validate_explicit_solution(solution: object) -> None:
    if not isinstance(solution, dict) or set(solution) != {"routes"} or not isinstance(solution["routes"], list):
        raise ValueError("Expected an object containing a routes array.")
    seen = set()
    for route in solution["routes"]:
        if not isinstance(route, dict) or set(route) != {"truck_id", "stops"}:
            raise ValueError("Expected truck_id and stops for each route.")
        truck, stops = route["truck_id"], route["stops"]
        if not isinstance(truck, str) or not truck or truck in seen or not isinstance(stops, list):
            raise ValueError("Expected a unique truck ID and a stops array.")
        seen.add(truck)
        for stop in stops:
            if not isinstance(stop, dict) or set(stop) - {"station_id", "pickup", "drop", "edge_ids"}:
                raise ValueError("Unexpected stop fields.")
            if not isinstance(stop.get("station_id"), str) or not stop["station_id"]:
                raise ValueError("Expected a station ID for each stop.")
            edges = stop.get("edge_ids")
            if not isinstance(edges, list) or any(not isinstance(edge, str) or not edge for edge in edges):
                raise ValueError("Each stop requires an explicit edge_ids array.")
            for key in ("pickup", "drop"):
                count = stop.get(key, 0)
                if type(count) is not int or count < 0:
                    raise ValueError(f"{key} must be a non-negative integer.")


def _official(benchmark_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, "-B", str(benchmark_dir / "benchmark.py"), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValueError(f"Official {args[0]} exited with code {result.returncode}: {detail}")
    return result


def run_evaluation(benchmark_dir: Path, case_path: Path, solution_path: Path) -> EvaluationReport:
    """Replay a solution. A zero exit status can still yield an incomplete report."""
    report = json.loads(_official(benchmark_dir, "evaluate", str(case_path), str(solution_path)).stdout)
    if not isinstance(report, dict) or type(report.get("complete")) is not bool:
        raise ValueError("Invalid evaluator report.")
    for key in ("unmet_target", "reroute_count"):
        value = report.get(key)
        if type(value) is not int or value < 0:
            raise ValueError(f"Invalid evaluator report field: {key}")
    for key in ("distance_km", "makespan_minutes"):
        value = report.get(key)
        if type(value) not in (int, float) or not isfinite(value) or value < 0:
            raise ValueError(f"Invalid evaluator report field: {key}")
    return EvaluationReport(
        report["complete"], report["unmet_target"], report["distance_km"],
        report["makespan_minutes"], report["reroute_count"], report,
    )


def materialize_baseline(solution: dict[str, Any], report: EvaluationReport) -> dict[str, Any]:
    """Recover each stop's actual route from cumulative edge counts."""
    traced = {row["truck_id"]: row for row in report.trace["routes"]}
    routes = []
    for route in solution["routes"]:
        truck_id = route["truck_id"]
        trace = traced[truck_id]
        edges, visits = trace["edge_ids"], trace["visits"]
        stops = route["stops"]
        if len(visits) != len(stops):
            raise ValueError(f"Baseline left unvisited stops for {truck_id}.")
        offset = 0
        explicit = []
        for stop, visit in zip(stops, visits, strict=True):
            end = visit["edges_traversed"]
            if type(end) is not int or not offset <= end <= len(edges) or any(
                visit[key] != stop.get(key, 0) for key in ("station_id", "pickup", "drop")
            ):
                raise ValueError(f"Inconsistent evaluator trace for {truck_id}.")
            explicit.append({**stop, "edge_ids": edges[offset:end]})
            offset = end
        if offset != len(edges):
            raise ValueError(f"Baseline trace has edges without a visit for {truck_id}.")
        routes.append({"truck_id": truck_id, "stops": explicit})
    replay = {"routes": routes}
    validate_explicit_solution(replay)
    return replay


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


_FAILURES = (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, subprocess.SubprocessError)


def _row(
    identity: tuple[str, str, str], method: str, report: EvaluationReport, *,
    diagnostic: str = "", reroutes: int | None = None, project_unmet: int | None = None,
) -> CaseReport:
    unmet = max(report.unmet_target, project_unmet or 0)
    status = "complete" if report.complete and unmet == 0 and not diagnostic else "incomplete"
    return CaseReport(
        *identity, method, status, unmet, report.distance_km, report.makespan_minutes,
        report.reroute_count if reroutes is None else reroutes, diagnostic,
    )


def _project(
    scenario: Scenario, identity: tuple[str, str, str], solve: Solver, benchmark_dir: Path,
    case_path: Path, output: Path,
) -> CaseReport:
    result = solve(scenario)
    metrics = collect_metrics(result, graph=scenario.graph)
    unmet = sum(
        max(0, station.target - result.final_stock_by_station[station.id])
        for station in scenario.stations.values()
    )
    reasons = list(result.failure_reasons)
    if metrics.pending_stops:
        reasons.append(f"{metrics.pending_stops} pending stops")
    if any(result.final_load_by_truck[truck] for truck in scenario.trucks):
        reasons.append("Trucks still carry scooters")
    _write_json(output / "project_trace.json", {
        "metrics": asdict(metrics), "unmet_target": unmet,
        "failure_reasons": reasons, "events": [asdict(event) for event in result.event_log],
    })
    solution = export_solution(result)
    validate_explicit_solution(solution)
    path = output / "project.json"
    _write_json(path, solution)
    report = run_evaluation(benchmark_dir, case_path, path)
    _write_json(output / "project_evaluation.json", report.trace)
    return _row(identity, PROJECT, report, diagnostic="; ".join(reasons),
                reroutes=metrics.reroute_count, project_unmet=unmet)


def _baseline(
    identity: tuple[str, str, str], benchmark_dir: Path, case_path: Path, output: Path,
) -> list[CaseReport]:
    path = benchmark_dir / "results" / "solutions" / f"{identity[0]}.greedy.json"
    try:
        if not path.is_file():
            path = output / "baseline_automatic.json"
            _official(benchmark_dir, "solve", str(case_path), "--output", str(path))
        solution = _read_json(path)
        automatic = run_evaluation(benchmark_dir, case_path, path)
        _write_json(output / "baseline_automatic_evaluation.json", automatic.trace)
    except _FAILURES as error:
        return [
            CaseReport(*identity, BASELINE_AUTO, "error", error=str(error)),
            CaseReport(*identity, BASELINE, "error", error="Automatic evaluation failed."),
        ]

    rows = [_row(identity, BASELINE_AUTO, automatic)]
    try:
        replay_path = output / "baseline_explicit.json"
        _write_json(replay_path, materialize_baseline(solution, automatic))
        replay = run_evaluation(benchmark_dir, case_path, replay_path)
        _write_json(output / "baseline_explicit_evaluation.json", replay.trace)
        if (replay.complete != automatic.complete or replay.unmet_target != automatic.unmet_target
                or not isclose(replay.distance_km, automatic.distance_km, abs_tol=1e-9)
                or not isclose(replay.makespan_minutes, automatic.makespan_minutes, abs_tol=1e-9)):
            raise ValueError("Explicit replay differs from the automatic evaluation.")
        rows.append(_row(identity, BASELINE, replay))
    except _FAILURES as error:
        rows.append(CaseReport(*identity, BASELINE, "error", error=str(error)))
    return rows


def summarize(rows: list[CaseReport]) -> dict[str, Any]:
    methods = {}
    for method in dict.fromkeys(row.method for row in rows):
        cohort = [row for row in rows if row.method == method]
        unmet = [row.unmet_target for row in cohort if row.unmet_target is not None]
        complete = [row for row in cohort if row.status == "complete"]
        methods[method] = {
            "cases": len(cohort),
            "complete": len(complete),
            "incomplete": sum(row.status == "incomplete" for row in cohort),
            "errors": sum(row.status == "error" for row in cohort),
            "unmet_target": sum(unmet),
            "cases_with_unmet_data": len(unmet),
            "reroutes_recorded": sum(row.reroute_count or 0 for row in cohort),
            "mean_complete_distance_km": mean(row.distance_km for row in complete) if complete else None,
            "mean_complete_makespan_minutes": mean(row.makespan_minutes for row in complete) if complete else None,
        }
    project = {row.case_id: row for row in rows if row.method == PROJECT and row.status == "complete"}
    baseline = {row.case_id: row for row in rows if row.method == BASELINE and row.status == "complete"}
    matched = sorted(project.keys() & baseline.keys())
    paired: dict[str, Any] = {"cases": len(matched)}
    for metric in ("distance_km", "makespan_minutes"):
        project_values = [getattr(project[case], metric) for case in matched]
        baseline_values = [getattr(baseline[case], metric) for case in matched]
        paired[metric] = {
            "project_mean": mean(project_values) if matched else None,
            "baseline_mean": mean(baseline_values) if matched else None,
            "mean_delta_project_minus_baseline": mean(
                a - b for a, b in zip(project_values, baseline_values, strict=True)
            ) if matched else None,
        }
    return {"methods": methods, "matched_complete": paired}


def run_manifest(
    benchmark_dir: Path, output_dir: Path, *, solve: Solver | None,
    case_ids: set[str] | None = None,
) -> SuiteReport:
    """Evaluate in ID order and retain reports for successful and failed cases."""
    benchmark_dir, output_dir = benchmark_dir.resolve(), output_dir.resolve()
    if output_dir.is_relative_to(benchmark_dir):
        raise ValueError("Use an output directory outside the benchmark archive.")
    entries = _read_json(benchmark_dir / "manifest.json")["cases"]
    by_id = {}
    for entry in entries:
        case_id = entry["id"]
        if not isinstance(case_id, str) or not case_id or not all(
            char.isascii() and (char.isalnum() or char in "_-") for char in case_id
        ) or case_id in by_id:
            raise ValueError(f"Invalid or duplicate manifest case ID: {case_id!r}")
        by_id[case_id] = entry
    selected = set(by_id) if case_ids is None else case_ids
    if missing := selected - by_id.keys():
        raise ValueError(f"Unknown manifest case IDs: {', '.join(sorted(missing))}")
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for case_id in sorted(selected):
        entry = by_id[case_id]
        identity = (case_id, entry["difficulty"], entry["period"])
        case_path = (benchmark_dir / entry["file"]).resolve()
        output = output_dir / case_id
        if not case_path.is_relative_to(benchmark_dir) or output.resolve().is_relative_to(benchmark_dir):
            raise ValueError(f"Case or output path escapes its intended directory: {case_id}")
        output.mkdir(exist_ok=True)
        if solve is not None:
            try:
                scenario = load_case(case_path)
                if (scenario.id, scenario.difficulty, scenario.period) != identity:
                    raise ValueError("Case identity does not match the manifest.")
                rows.append(_project(scenario, identity, solve, benchmark_dir, case_path, output))
            except _FAILURES as error:
                rows.append(CaseReport(*identity, PROJECT, "error", error=str(error)))
        rows.extend(_baseline(identity, benchmark_dir, case_path, output))

    with (output_dir / "cases.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=tuple(CaseReport.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(map(asdict, rows))
    summary = summarize(rows)
    _write_json(output_dir / "summary.json", summary)
    return SuiteReport(len(selected), tuple(rows), summary)
