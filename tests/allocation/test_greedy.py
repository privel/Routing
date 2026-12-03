"""Acceptance checks for the allocator and the planner handoff."""

from collections.abc import Mapping
from dataclasses import replace

import pytest

from src.application.planner import Planner
from src.domain.algorithms.greedy import GreedyAllocator
from src.domain.graph import Graph
from src.domain.models import (
    AllocationPlan,
    ClosureEvent,
    CostKind,
    Edge,
    Node,
    Path,
    Period,
    PlanningInput,
    Scenario,
    Station,
    StopIntent,
    Truck,
)


class RouteDouble:
    def __init__(self, legs: Mapping[tuple[str, str], Path]) -> None:
        self.legs = legs
        self.queries: list[tuple[str, str, Period, frozenset[str], CostKind]] = []

    def find_path(
        self,
        graph: Graph,
        source: str,
        target: str,
        *,
        period: Period,
        closed_edge_ids: frozenset[str],
        cost: CostKind = "minutes",
    ) -> Path | None:
        self.queries.append((source, target, period, closed_edge_ids, cost))
        if source == target:
            return Path((), 0.0, 0.0)
        return self.legs.get((source, target))


def make_input(
    stations: tuple[Station, ...],
    trucks: tuple[Truck, ...],
    *,
    deadline: float = 30.0,
    edges: tuple[Edge, ...] = (),
) -> PlanningInput:
    node_ids = {station.node_id for station in stations}
    node_ids.update(truck.start_node_id for truck in trucks)
    for edge in edges:
        node_ids.update((edge.from_node_id, edge.to_node_id))
    return PlanningInput(
        graph=Graph((Node(node_id) for node_id in sorted(node_ids)), edges),
        period="morning",
        deadline_minutes=deadline,
        stations={station.id: station for station in stations},
        trucks={truck.id: truck for truck in trucks},
    )


def assert_conserved(data: PlanningInput, plan: AllocationPlan) -> None:
    stock = {station_id: station.available for station_id, station in data.stations.items()}
    loads = {truck_id: truck.initial_load for truck_id, truck in data.trucks.items()}
    total = sum(stock.values()) + sum(loads.values())
    for truck_id, stops in plan.stops_by_truck.items():
        for stop in stops:
            stock[stop.station_id] += stop.drop - stop.pickup
            loads[truck_id] += stop.pickup - stop.drop
            station = data.stations[stop.station_id]
            assert min(station.available, station.target) <= stock[station.id]
            assert stock[station.id] <= max(station.available, station.target)
            assert 0 <= loads[truck_id] <= data.trucks[truck_id].capacity
            assert sum(stock.values()) + sum(loads.values()) == total
    assert loads == {truck_id: truck.initial_load for truck_id, truck in data.trucks.items()}
    assert plan.unresolved_deficit_by_station == {
        station_id: station.target - stock[station_id]
        for station_id, station in data.stations.items()
        if stock[station_id] < station.target
    }


def test_balanced_case_has_no_stops_or_route_queries() -> None:
    data = make_input((Station("s", "A", 4, 4),), (Truck("v", "A", 10, 0),))
    router = RouteDouble({})

    assert GreedyAllocator().allocate(data, router) == AllocationPlan({}, {})
    assert router.queries == []


def test_over_capacity_transfer_takes_multiple_trips_without_mutating_input() -> None:
    data = make_input(
        (Station("pickup", "P", 17, 4), Station("drop", "D", 2, 15)),
        (Truck("v", "P", 10, 0),),
    )
    router = RouteDouble({("P", "D"): Path(("PD",), 3, 2), ("D", "P"): Path(("DP",), 3, 2)})
    original_stations, original_trucks = dict(data.stations), dict(data.trucks)

    plan = GreedyAllocator().allocate(data, router)

    assert plan == AllocationPlan(
        {"v": (
            StopIntent("pickup", pickup=10),
            StopIntent("drop", drop=10),
            StopIntent("pickup", pickup=3),
            StopIntent("drop", drop=3),
        )},
        {},
    )
    assert data.stations == original_stations
    assert data.trucks == original_trucks
    assert len(router.queries) == 3
    assert_conserved(data, plan)


def test_two_trucks_cannot_double_book_the_same_surplus() -> None:
    data = make_input(
        (Station("pickup", "P", 5, 0), Station("need-a", "A", 0, 4), Station("need-b", "B", 0, 4)),
        (Truck("v2", "P", 3, 0), Truck("v1", "P", 3, 0)),
    )
    router = RouteDouble({("P", "A"): Path(("PA",), 1, 1), ("P", "B"): Path(("PB",), 1, 1)})

    plan = GreedyAllocator().allocate(data, router)

    assert plan == AllocationPlan(
        {
            "v1": (StopIntent("pickup", pickup=3), StopIntent("need-a", drop=3)),
            "v2": (StopIntent("pickup", pickup=2), StopIntent("need-b", drop=2)),
        },
        {"need-a": 1, "need-b": 2},
    )
    assert_conserved(data, plan)


@pytest.mark.parametrize(("deadline", "moved"), [(4.999, 0), (5.0, 3)])
def test_deadline_includes_approach_and_previous_delivery_time(deadline: float, moved: int) -> None:
    data = make_input(
        (Station("pickup", "P", 6, 0), Station("drop", "D", 0, 6)),
        (Truck("v", "S", 3, 0),),
        deadline=deadline,
    )
    router = RouteDouble({
        ("S", "P"): Path(("SP",), 2, 1),
        ("P", "D"): Path(("PD",), 3, 2),
        ("D", "P"): Path(("DP",), 2, 1),
    })

    plan = GreedyAllocator().allocate(data, router)

    expected_stops = {}
    if moved:
        expected_stops["v"] = (StopIntent("pickup", pickup=3), StopIntent("drop", drop=3))
    assert plan == AllocationPlan(expected_stops, {"drop": 6 - moved})
    assert_conserved(data, plan)


def test_unreachable_delivery_preserves_work_that_can_be_completed() -> None:
    data = make_input(
        (Station("pickup", "P", 6, 0), Station("drop", "D", 0, 3), Station("isolated", "X", 0, 3)),
        (Truck("v", "P", 10, 0),),
    )
    router = RouteDouble({("P", "D"): Path(("PD",), 2, 1)})

    plan = GreedyAllocator().allocate(data, router)

    assert plan == AllocationPlan(
        {"v": (StopIntent("pickup", pickup=3), StopIntent("drop", drop=3))},
        {"isolated": 3},
    )
    assert_conserved(data, plan)


def test_existing_cargo_counts_against_free_capacity() -> None:
    data = make_input(
        (Station("pickup", "P", 5, 0), Station("drop", "D", 0, 5)),
        (Truck("v", "P", 5, 2), Truck("full", "P", 5, 5)),
    )
    router = RouteDouble({("P", "D"): Path(("PD",), 2, 1)})

    plan = GreedyAllocator().allocate(data, router)

    assert plan == AllocationPlan(
        {"v": (StopIntent("pickup", pickup=3), StopIntent("drop", drop=3))},
        {"drop": 2},
    )
    assert_conserved(data, plan)


@pytest.mark.parametrize(
    "z_approach",
    [Path(("ZP",), 4, 1), Path(("ZP",), 1, 3)],
    ids=("distance-before-finish-time", "finish-time-breaks-score-tie"),
)
def test_truck_ranking_uses_approach_distance_then_finish_time(z_approach: Path) -> None:
    data = make_input(
        (Station("pickup", "P", 1, 0), Station("drop", "D", 0, 1)),
        (Truck("a-truck", "A", 10, 0), Truck("z-truck", "Z", 10, 0)),
    )
    router = RouteDouble({
        ("A", "P"): Path(("AP",), 2, 3),
        ("Z", "P"): z_approach,
        ("P", "D"): Path(("PD",), 1, 1),
    })

    plan = GreedyAllocator().allocate(data, router)

    assert set(plan.stops_by_truck) == {"z-truck"}


def test_stable_truck_pickup_and_drop_ids_break_exact_ties() -> None:
    data = make_input(
        (
            Station("z-source", "P", 2, 0),
            Station("a-source", "P", 2, 0),
            Station("z-dest", "D", 0, 2),
            Station("a-dest", "D", 0, 2),
        ),
        (Truck("z-truck", "P", 2, 0), Truck("a-truck", "P", 2, 0)),
    )
    router = RouteDouble({("P", "D"): Path(("PD",), 1, 1)})
    expected = AllocationPlan(
        {
            "a-truck": (StopIntent("a-source", pickup=2), StopIntent("a-dest", drop=2)),
            "z-truck": (StopIntent("z-source", pickup=2), StopIntent("z-dest", drop=2)),
        },
        {},
    )

    assert GreedyAllocator().allocate(data, router) == expected
    reordered = replace(
        data,
        stations=dict(sorted(data.stations.items())),
        trucks=dict(sorted(data.trucks.items())),
    )
    assert GreedyAllocator().allocate(reordered, router) == expected


def test_planner_excludes_future_closures_and_allocator_passes_observed_closures() -> None:
    data = make_input(
        (Station("pickup", "P", 1, 0), Station("drop", "D", 0, 1)),
        (Truck("v", "P", 10, 0),),
        edges=(Edge("PD", "P", "D", 1, {"morning": 1}),),
    )
    scenario = Scenario(
        id="test",
        difficulty="control",
        period=data.period,
        deadline_minutes=data.deadline_minutes,
        graph=data.graph,
        stations=data.stations,
        trucks=data.trucks,
        events=(ClosureEvent(0, ("PD",)),),
    )
    router = RouteDouble({("P", "D"): Path(("PD",), 1, 1)})
    allocator = GreedyAllocator()

    assert Planner().plan(scenario, router, allocator).unresolved_deficit_by_station == {}
    assert router.queries == [
        ("P", "P", "morning", frozenset(), "minutes"),
        ("P", "D", "morning", frozenset(), "minutes"),
    ]
    router.queries.clear()

    closed_edges = frozenset({"PD"})
    allocator.allocate(replace(data, closed_edge_ids=closed_edges), router)
    assert router.queries == [
        ("P", "P", "morning", closed_edges, "minutes"),
        ("P", "D", "morning", closed_edges, "minutes"),
    ]


def test_real_dijkstra_uses_fastest_path_and_respects_observed_closures() -> None:
    dijkstra = pytest.importorskip("src.domain.algorithms.dijkstra")
    data = make_input(
        (Station("a", "A", 6, 0), Station("d", "D", 0, 6)),
        (Truck("v0", "A", 10, 0),),
        deadline=8,
        edges=(
            Edge("A_D", "A", "D", 1.0, {"morning": 9}),
            Edge("A_X", "A", "X", 1.2, {"morning": 2}),
            Edge("X_C", "X", "C", 1.1, {"morning": 3}),
            Edge("C_D", "C", "D", 1.1, {"morning": 3}),
        ),
    )
    allocator = GreedyAllocator()
    router = dijkstra.DijkstraRouter()
    path = router.find_path(data.graph, "A", "D", period=data.period, closed_edge_ids=frozenset())
    assert path is not None
    assert path.edge_ids == ("A_X", "X_C", "C_D")
    assert path.minutes == 8
    assert path.distance_km == pytest.approx(3.4)

    plan = allocator.allocate(data, router)
    assert plan == AllocationPlan({"v0": (StopIntent("a", pickup=6), StopIntent("d", drop=6))}, {})
    assert_conserved(data, plan)

    closed_snapshot = replace(data, closed_edge_ids=frozenset({"X_C"}))
    assert allocator.allocate(closed_snapshot, router) == AllocationPlan({}, {"d": 6})
