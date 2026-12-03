"""Contract checks for the graph and benchmark adapter."""

import json
from pathlib import Path

import pytest

from src.domain.graph import Graph
from src.domain.models import Edge, ExecutedStop, Node, SimulationResult, StopIntent
from src.infrastructure.benchmark_adapter import export_solution, load_case


@pytest.fixture
def case() -> dict:
    weights = {"morning": 2, "daytime": 3, "evening": 1, "night": 4}
    return {
        "id": "test_case",
        "difficulty": "control",
        "version": 2,
        "distance_model": "weighted_graph",
        "day_type": "weekday",
        "period": "morning",
        "deadline_minutes": 180,
        "nodes": [{"id": "A", "x_km": 0, "y_km": 0}, {"id": "B"}, {"id": "X"}],
        "edges": [
            {"id": "AB", "from": "A", "to": "B", "distance_km": 1, "travel_minutes": weights.copy()},
            {"id": "BA", "from": "B", "to": "A", "distance_km": 2, "travel_minutes": weights.copy()},
        ],
        "stations": [
            {"id": "a", "node_id": "A", "available": 150, "target": 140},
            {"id": "b", "node_id": "B", "available": 0, "target": 10},
        ],
        "trucks": [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
            {"id": "v1", "start_node_id": "B", "capacity": 10, "initial_load": 0},
        ],
        "events": [{"at_minute": 4, "edge_ids": ["AB"]}, {"at_minute": 1, "edge_ids": ["BA"]}],
    }


def write_case(case: dict, tmp_path: Path) -> Path:
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case), encoding="utf-8-sig")
    return path


def test_graph_preserves_direction_and_parallel_edges() -> None:
    a, b, junction = Node("a"), Node("b"), Node("x")
    first = Edge("first", "a", "b", 1.0, {"morning": 2.0})
    second = Edge("second", "a", "b", 2.0, {"morning": 1.0})
    reverse = Edge("reverse", "b", "a", 3.0, {"morning": 3.0})
    graph = Graph((a, b, junction), (second, reverse, first))

    assert graph.outgoing("a") == (first, second)
    assert graph.outgoing("b") == (reverse,)
    assert graph.outgoing("x") == ()
    assert graph.edge("second") == second
    with pytest.raises(ValueError, match="Unknown node"):
        graph.outgoing("missing")
    with pytest.raises(ValueError, match="Unknown edge"):
        graph.edge("missing")


def test_graph_rejects_repeated_edge_ids() -> None:
    edge = Edge("same", "a", "b", 1.0, {"morning": 2.0})
    with pytest.raises(ValueError, match="repeated edge"):
        Graph([Node("a"), Node("b")], [edge, edge])


def test_loads_period_weights_optional_coordinates_and_closures(case: dict, tmp_path: Path) -> None:
    scenario = load_case(write_case(case, tmp_path))

    assert scenario.period == "morning"
    assert scenario.graph.edge("AB").travel_minutes["evening"] == 1
    assert scenario.graph.edge("BA").distance_km == 2
    assert scenario.graph.nodes["A"].x_km == 0
    assert scenario.graph.nodes["X"].x_km is None
    assert {station.node_id for station in scenario.stations.values()} == {"A", "B"}
    assert tuple(event.edge_ids for event in scenario.events) == (("BA",), ("AB",))


@pytest.mark.parametrize(
    ("section", "key", "value", "message"),
    [
        ("edges", "from", "Z", "endpoints"),
        ("edges", "distance_km", 0, "positive"),
        ("edges", "travel_minutes", {"morning": 1}, "all four periods"),
        ("stations", "available", True, "non-negative integer"),
        ("stations", "target", 139, "matching stock"),
        ("trucks", "capacity", 11, "capacity 10"),
        ("events", "edge_ids", ["missing"], "unknown or repeated"),
        ("events", "at_minute", 180, "before the deadline"),
    ],
)
def test_rejects_bad_benchmark_records(
    case: dict, tmp_path: Path, section: str, key: str, value: object, message: str
) -> None:
    case[section][0][key] = value
    with pytest.raises(ValueError, match=message):
        load_case(write_case(case, tmp_path))


def test_exports_explicit_paths_and_omits_idle_trucks() -> None:
    fixture_path = Path(__file__).parents[1] / "fixtures" / "edge_submitted_detour.solution.json"
    expected = json.loads(fixture_path.read_text(encoding="utf-8"))
    result = SimulationResult(
        executed_stops_by_truck={
            "v1": (),
            "v0": (
                ExecutedStop(StopIntent("a", pickup=6), (), 0),
                ExecutedStop(StopIntent("d", drop=6), ("A_X", "X_C", "C_D"), 8),
            ),
        },
        final_stock_by_station={"a": 0, "d": 6},
        final_load_by_truck={"v0": 0, "v1": 0},
        traversals_by_truck={},
        pending_stops_by_truck={},
        event_log=(),
        failure_reasons=(),
    )

    assert export_solution(result) == expected
