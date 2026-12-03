"""Run the benchmark or open the routing dashboard."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable
from dataclasses import asdict
from pathlib import Path

from src.domain.models import AllocationPlan, ClosureEvent, Scenario, SimulationResult
from src.infrastructure.benchmark_runner import run_evaluation, run_manifest

ProjectRun = Callable[
    [Scenario, Iterable[ClosureEvent] | None], tuple[AllocationPlan, SimulationResult]
]


def build_project() -> ProjectRun:
    """Wire the feature owners' implementations once they land on develop."""
    from src.application.planner import Planner
    from src.application.simulation import Simulation
    from src.domain.algorithms.astar import AStarRouter
    from src.domain.algorithms.dijkstra import DijkstraRouter
    from src.domain.algorithms.greedy import GreedyAllocator

    planner, simulator = Planner(), Simulation()
    allocator, initial, replanner = GreedyAllocator(), DijkstraRouter(), AStarRouter()

    def run(
        scenario: Scenario, events: Iterable[ClosureEvent] | None = None,
    ) -> tuple[AllocationPlan, SimulationResult]:
        plan = planner.plan(scenario, initial, allocator)
        result = simulator.run(scenario, plan, initial_router=initial, replanner=replanner, events=events)
        return plan, result

    return run


def dashboard(argv: list[str]) -> int:
    from src.presentation.dashboard import show_dashboard

    parser = argparse.ArgumentParser(description="Streamlit dashboard options")
    parser.add_argument("benchmark_dir", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args(argv)
    try:
        project, message = build_project(), ""
    except ImportError as error:
        project, message = None, f"Project simulation unavailable. {error}"
    default_output = "benchmark" if project else "official-baseline"
    summary = args.summary or Path("outputs") / default_output / "summary.json"
    show_dashboard(args.benchmark_dir.resolve(), summary.resolve(),
                   project=project, import_error=message)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Dashboard: python -m streamlit run main.py -- dashboard BENCHMARK_DIR",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("evaluate", help="Run the official evaluator on one solution.")
    replay.add_argument("benchmark_dir", type=Path)
    replay.add_argument("case_path", type=Path)
    replay.add_argument("solution_path", type=Path)
    manifest = commands.add_parser("benchmark", help="Run the cases listed in manifest.json.")
    manifest.add_argument("benchmark_dir", type=Path)
    manifest.add_argument("--output", type=Path)
    manifest.add_argument("--case", action="append", help="Case ID. Repeat to select multiple cases.")
    manifest.add_argument("--baseline-only", action="store_true", help="Run the official baseline and its explicit replay.")
    manifest.add_argument("--strict", action="store_true", help="Also return a nonzero status for incomplete runs.")
    commands.add_parser("dashboard", help="Open the Streamlit dashboard using the command in the help footer.")
    actual = sys.argv[1:] if argv is None else argv
    if actual[:1] == ["dashboard"]:
        return dashboard(actual[1:])
    args = parser.parse_args(actual)
    try:
        if args.command == "evaluate":
            report = run_evaluation(args.benchmark_dir, args.case_path, args.solution_path)
            print(json.dumps({key: value for key, value in asdict(report).items() if key != "trace"}, indent=2))
            return int(not report.complete or report.unmet_target != 0)

        solve = None
        output = args.output or Path("outputs/official-baseline" if args.baseline_only else "outputs/benchmark")
        if not args.baseline_only:
            project = build_project()

            def solve(scenario: Scenario) -> SimulationResult:
                return project(scenario, None)[1]

        suite = run_manifest(args.benchmark_dir, output, solve=solve,
                             case_ids=set(args.case) if args.case else None)
        print(json.dumps(suite.summary, indent=2))
        print(f"{suite.case_count} cases recorded in {output.resolve()}")
        return int(any(row.status == "error" or (args.strict and row.status == "incomplete") for row in suite.rows))
    except (ImportError, OSError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    status = main()
    if status:
        raise SystemExit(status)
