import pytest

from src.domain.graph import Graph
from src.domain.models import (
    AllocationPlan, Edge, ExecutedStop, Node, Scenario, SimulationEvent, SimulationResult,
    Station, StopIntent, Traversal, Truck,
)
from src.presentation.dashboard import network_chart, positions, project_view


def sample():
    graph = Graph([Node("a"), Node("b")], [Edge("ab", "a", "b", 2.5, {"morning": 4})])
    scenario = Scenario("demo", "edge", "morning", 30, graph, {"s": Station("s", "b", 3, 4)},
                        {"t": Truck("t", "a", 10, 1)}, ())
    intent = StopIntent("s", drop=1)
    plan = AllocationPlan({"t": (intent,)}, {})
    result = SimulationResult(
        {"t": (ExecutedStop(intent, ("ab",), 4),)}, {"s": 4}, {"t": 0},
        {"t": (Traversal("ab", 0, 4),)}, {},
        (SimulationEvent("reroute", 0, "t", "a", ("blocked",), ("ab",)),), (),
    )
    return scenario, plan, result


def test_project_view_reports_distances_and_closure_trace():
    run = project_view(*sample())
    assert (run.distance_km, run.makespan_minutes, run.unmet_target, run.reroute_count) == (2.5, 4, 0, 1)
    assert run.plan[0]["Drop"] == 1
    assert run.visits[0]["Edges"] == "ab"
    assert run.events[0]["Replacement"] == "ab"


def test_map_places_truck_halfway_along_active_edge():
    pytest.importorskip("plotly")
    scenario, plan, result = sample()
    coords = positions(scenario)
    assert len(set(coords.values())) == 2
    chart = network_chart(scenario, project_view(scenario, plan, result), {"ab"}, 2)
    assert any(trace.name == "Closed roads" for trace in chart.data)
    truck = next(trace for trace in chart.data if trace.name == "Trucks")
    assert truck.x[0] == pytest.approx((coords["a"][0] + coords["b"][0]) / 2)
    assert truck.y[0] == pytest.approx((coords["a"][1] + coords["b"][1]) / 2)


@pytest.mark.parametrize(("minute", "station_label", "truck_label"), [
    (2, "s · 3/4", "t · load 1"),
    (4, "s · 4/4", "t · load 0"),
])
def test_playback_inventory_changes_on_arrival(
    minute: float, station_label: str, truck_label: str,
) -> None:
    pytest.importorskip("plotly")
    scenario, plan, result = sample()
    chart = network_chart(scenario, project_view(scenario, plan, result), set(), minute)
    labels = {trace.name: trace.text for trace in chart.data}
    assert labels["Stations"] == (station_label,)
    assert labels["Trucks"] == (truck_label,)
