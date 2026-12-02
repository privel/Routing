from __future__ import annotations

from src.application.simulation import Simulation
from src.domain.graph import Graph
from src.domain.models import (
    AllocationPlan,
    ClosureEvent,
    Edge,
    Node,
    Path,
    Scenario,
    Station,
    StopIntent,
    Truck,
)
from src.infrastructure.benchmark_adapter import export_solution


def edge(edge_id: str, source: str, target: str, minutes: float = 1.0) -> Edge:
    return Edge(
        edge_id,
        source,
        target,
        distance_km=minutes,
        travel_minutes={
            "morning": minutes,
            "daytime": minutes,
            "evening": minutes,
            "night": minutes,
        },
    )


def scenario(
    nodes: tuple[str, ...],
    edges: tuple[Edge, ...],
    stations: tuple[Station, ...],
    trucks: tuple[Truck, ...],
    *,
    deadline: float = 100.0,
    events: tuple[ClosureEvent, ...] = (),
) -> Scenario:
    return Scenario(
        id="test",
        difficulty="control",
        period="morning",
        deadline_minutes=deadline,
        graph=Graph((Node(node_id) for node_id in nodes), edges),
        stations={station.id: station for station in stations},
        trucks={truck.id: truck for truck in trucks},
        events=events,
    )


class RouterDouble:
    def __init__(self, routes: dict[tuple[str, str], tuple[str, ...] | None]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, str, frozenset[str]]] = []

    def find_path(
        self,
        graph: Graph,
        source: str,
        target: str,
        *,
        period: str,
        closed_edge_ids: frozenset[str],
        cost: str = "minutes",
    ) -> Path | None:
        self.calls.append((source, target, closed_edge_ids))
        edge_ids = self.routes.get((source, target))
        if edge_ids is None:
            return None
        if edge_ids and any(graph.edge(edge_id).id in closed_edge_ids for edge_id in edge_ids):
            return None

        minutes = sum(
            graph.edge(edge_id).travel_minutes[period]
            for edge_id in edge_ids
        )
        distance = sum(graph.edge(edge_id).distance_km for edge_id in edge_ids)
        return Path(tuple(edge_ids), minutes, distance)


def test_simultaneous_vans_are_tie_broken_by_truck_id_and_compete_for_stock() -> None:
    test_scenario = scenario(
        ("A", "B"),
        (
            edge("edge-first", "A", "B"),
            edge("edge-near", "A", "B"),
            edge("edge-late", "A", "B"),
        ),
        (Station("s", "A", available=1, target=1),),
        (
            Truck("v1", "A", capacity=10, initial_load=0),
            Truck("v0", "A", capacity=10, initial_load=0),
        ),
    )
    plan = AllocationPlan(
        stops_by_truck={
            "v0": (StopIntent("s", pickup=1),),
            "v1": (StopIntent("s", pickup=1),),
        },
        unresolved_deficit_by_station={"s": 0},
    )
    router = RouterDouble({})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=router,
        replanner=router,
    )

    assert result.executed_stops_by_truck["v0"][0].arrival_minute == 0
    assert result.executed_stops_by_truck["v0"][0].edge_ids == ()
    assert result.executed_stops_by_truck["v1"] == ()
    assert result.pending_stops_by_truck["v1"] == (StopIntent("s", pickup=1),)
    assert result.final_stock_by_station == {"s": 0}
    assert result.final_load_by_truck == {"v0": 1, "v1": 0}
    assert any("insufficient stock" in reason for reason in result.failure_reasons)


def test_exact_at_entry_closure_is_applied_before_departure() -> None:
    test_scenario = scenario(
        ("A", "B", "D"),
        (edge("AB", "A", "B"), edge("AD", "A", "D"), edge("DB", "D", "B")),
        (Station("s", "B", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(0.0, ("AB",)),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", pickup=0, drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )
    initial = RouterDouble({("A", "B"): ("AB",)})
    replanner = RouterDouble({("A", "B"): ("AD", "DB")})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=initial,
        replanner=replanner,
    )

    assert result.executed_stops_by_truck["v0"][0].edge_ids == ("AD", "DB")
    assert result.traversals_by_truck["v0"][-1].arrive_minute == 2
    assert any(event.kind == "replan" for event in result.event_log)
    assert not any(event.kind == "reroute" for event in result.event_log)


def test_closure_during_traversal_finishes_active_edge_then_replans_at_next_node() -> None:
    test_scenario = scenario(
        ("A", "B", "C", "D"),
        (
            edge("AB", "A", "B"),
            edge("BC", "B", "C"),
            edge("BD", "B", "D"),
            edge("DC", "D", "C"),
        ),
        (Station("s", "C", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(0.5, ("BC",)),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )
    initial = RouterDouble({("A", "C"): ("AB", "BC")})
    replanner = RouterDouble({("B", "C"): ("BD", "DC")})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=initial,
        replanner=replanner,
    )

    assert tuple(item.edge_id for item in result.traversals_by_truck["v0"]) == (
        "AB",
        "BD",
        "DC",
    )
    assert result.executed_stops_by_truck["v0"][0].edge_ids == ("AB", "BD", "DC")
    assert replanner.calls[0][0:2] == ("B", "C")
    assert replanner.calls[0][2] == frozenset({"BC"})
    (reroute,) = (event for event in result.event_log if event.kind == "reroute")
    assert reroute.node_id == "B"
    assert reroute.edge_ids == ("BC",)
    assert reroute.replacement_edge_ids == ("BD", "DC")


def test_closure_exactly_at_junction_arrival_applies_before_next_departure() -> None:
    test_scenario = scenario(
        ("A", "B", "C"),
        (edge("AB", "A", "B"), edge("BC", "B", "C")),
        (Station("s", "C", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(1.0, ("BC",)),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )
    initial = RouterDouble({("A", "C"): ("AB", "BC")})
    replanner = RouterDouble({})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=initial,
        replanner=replanner,
    )

    assert tuple(item.edge_id for item in result.traversals_by_truck["v0"]) == ("AB",)
    assert result.executed_stops_by_truck["v0"] == ()
    assert result.pending_stops_by_truck["v0"]


def test_empty_path_stop_executes_at_current_node() -> None:
    test_scenario = scenario(
        ("A",),
        (),
        (Station("s", "A", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )
    router = RouterDouble({})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=router,
        replanner=router,
    )

    executed = result.executed_stops_by_truck["v0"][0]
    assert executed.edge_ids == ()
    assert executed.arrival_minute == 0
    assert result.final_stock_by_station == {"s": 1}
    assert result.final_load_by_truck == {"v0": 0}


def test_pickup_at_start_is_followed_by_delivery_without_waiting() -> None:
    test_scenario = scenario(
        ("A", "B"),
        (edge("AB", "A", "B"),),
        (Station("pickup", "A", 4, 0), Station("delivery", "B", 0, 4)),
        (Truck("v0", "A", capacity=10, initial_load=0),),
    )
    pickup = StopIntent("pickup", pickup=4)
    delivery = StopIntent("delivery", drop=4)
    plan = AllocationPlan({"v0": (pickup, delivery)}, {})
    router = RouterDouble({("A", "B"): ("AB",)})

    result = Simulation.run(test_scenario, plan, initial_router=router, replanner=router)

    assert [
        (stop.intent, stop.edge_ids, stop.arrival_minute)
        for stop in result.executed_stops_by_truck["v0"]
    ] == [
        (pickup, (), 0.0),
        (delivery, ("AB",), 1.0),
    ]
    assert result.traversals_by_truck["v0"][0].depart_minute == 0.0
    assert result.final_stock_by_station == {"pickup": 0, "delivery": 4}
    assert result.final_load_by_truck == {"v0": 0}
    assert result.pending_stops_by_truck == {"v0": ()}
    assert result.failure_reasons == ()


def test_consecutive_same_node_stops_keep_truck_order_after_simultaneous_arrivals() -> None:
    test_scenario = scenario(
        ("A", "B", "C"),
        (edge("AC", "A", "C"), edge("BC", "B", "C")),
        (Station("first", "C", 1, 0), Station("shared", "C", 1, 0)),
        (Truck("v1", "B", 10, 0), Truck("v0", "A", 10, 0)),
    )
    first = StopIntent("first", pickup=1)
    shared = StopIntent("shared", pickup=1)
    plan = AllocationPlan({"v0": (first, shared), "v1": (shared,)}, {})
    router = RouterDouble({("A", "C"): ("AC",), ("B", "C"): ("BC",)})

    result = Simulation.run(test_scenario, plan, initial_router=router, replanner=router)

    assert [
        (stop.intent, stop.edge_ids, stop.arrival_minute)
        for stop in result.executed_stops_by_truck["v0"]
    ] == [
        (first, ("AC",), 1.0),
        (shared, (), 1.0),
    ]
    assert result.final_load_by_truck == {"v0": 2, "v1": 0}
    assert result.pending_stops_by_truck == {"v0": (), "v1": (shared,)}


def test_late_arrival_leaves_work_pending() -> None:
    test_scenario = scenario(
        ("A", "B"),
        (edge("AB", "A", "B", minutes=6),),
        (Station("s", "B", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        deadline=5,
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )
    router = RouterDouble({("A", "B"): ("AB",)})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=router,
        replanner=router,
    )

    assert result.executed_stops_by_truck["v0"] == ()
    assert result.pending_stops_by_truck["v0"]
    assert any("deadline" in reason for reason in result.failure_reasons)


def test_unreachable_remaining_work_is_pending_without_exception() -> None:
    test_scenario = scenario(
        ("A", "B"),
        (),
        (Station("s", "B", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
    )
    plan = AllocationPlan(
        stops_by_truck={
            "v0": (
                StopIntent("s", drop=1),
                StopIntent("s", drop=1),
            )
        },
        unresolved_deficit_by_station={"s": 1},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert result.executed_stops_by_truck["v0"] == ()
    assert result.pending_stops_by_truck["v0"]
    assert any("unreachable" in reason for reason in result.failure_reasons)


def test_drop_is_applied_before_pickup_at_the_same_stop() -> None:
    test_scenario = scenario(
        ("A",),
        (),
        (Station("s", "A", available=1, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=4),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", pickup=3, drop=2),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert result.executed_stops_by_truck["v0"][0].intent == StopIntent(
        "s", pickup=3, drop=2
    )
    assert result.final_stock_by_station == {"s": 0}
    assert result.final_load_by_truck == {"v0": 5}
    assert result.pending_stops_by_truck["v0"] == ()


def test_stock_validation_accepts_exact_drop_and_pickup_boundary() -> None:
    test_scenario = scenario(
        ("A",),
        (),
        (Station("s", "A", available=1, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", pickup=2, drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert len(result.executed_stops_by_truck["v0"]) == 1
    assert result.final_stock_by_station == {"s": 0}
    assert result.final_load_by_truck == {"v0": 2}


def test_stock_validation_rejects_pickup_above_stock_plus_drop() -> None:
    test_scenario = scenario(
        ("A",),
        (),
        (Station("s", "A", available=1, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=4),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", pickup=3, drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert result.executed_stops_by_truck["v0"] == ()
    assert result.pending_stops_by_truck["v0"] == (
        StopIntent("s", pickup=3, drop=1),
    )
    assert result.final_stock_by_station == {"s": 1}
    assert result.final_load_by_truck == {"v0": 4}
    assert any("insufficient stock" in reason for reason in result.failure_reasons)


def test_truck_capacity_accepts_exact_capacity_boundary() -> None:
    test_scenario = scenario(
        ("A",),
        (),
        (Station("s", "A", available=2, target=2),),
        (Truck("v0", "A", capacity=10, initial_load=8),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", pickup=5, drop=3),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert len(result.executed_stops_by_truck["v0"]) == 1
    assert result.final_stock_by_station == {"s": 0}
    assert result.final_load_by_truck == {"v0": 10}


def test_truck_capacity_rejects_pickup_above_capacity() -> None:
    test_scenario = scenario(
        ("A",),
        (),
        (Station("s", "A", available=6, target=6),),
        (Truck("v0", "A", capacity=10, initial_load=8),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", pickup=6, drop=3),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert result.executed_stops_by_truck["v0"] == ()
    assert result.pending_stops_by_truck["v0"] == (
        StopIntent("s", pickup=6, drop=3),
    )
    assert result.final_stock_by_station == {"s": 6}
    assert result.final_load_by_truck == {"v0": 8}
    assert any("capacity" in reason for reason in result.failure_reasons)


def test_drop_cannot_exceed_truck_cargo() -> None:
    test_scenario = scenario(
        ("A",),
        (),
        (Station("s", "A", available=5, target=5),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", pickup=1, drop=2),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert result.executed_stops_by_truck["v0"] == ()
    assert result.pending_stops_by_truck["v0"] == (
        StopIntent("s", pickup=1, drop=2),
    )
    assert result.final_stock_by_station == {"s": 5}
    assert result.final_load_by_truck == {"v0": 1}
    assert any("drop exceeds cargo" in reason for reason in result.failure_reasons)


def test_remaining_stop_order_is_preserved_after_first_stop_succeeds() -> None:
    test_scenario = scenario(
        ("A", "B"),
        (),
        (
            Station("first", "A", available=0, target=1),
            Station("second", "B", available=0, target=1),
        ),
        (Truck("v0", "A", capacity=10, initial_load=1),),
    )
    plan = AllocationPlan(
        stops_by_truck={
            "v0": (
                StopIntent("first", drop=1),
                StopIntent("second", drop=1),
            )
        },
        unresolved_deficit_by_station={"first": 0, "second": 1},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
    )

    assert tuple(
        executed.intent for executed in result.executed_stops_by_truck["v0"]
    ) == (StopIntent("first", drop=1),)
    assert result.pending_stops_by_truck["v0"] == (
        StopIntent("second", drop=1),
    )
    assert result.final_stock_by_station == {"first": 1, "second": 0}
    assert result.final_load_by_truck == {"v0": 0}


def test_closing_active_edge_finishes_it_and_replans_from_destination() -> None:
    test_scenario = scenario(
        ("A", "B", "C", "D"),
        (
            edge("AB", "A", "B"),
            edge("BC", "B", "C"),
            edge("BD", "B", "D"),
            edge("DC", "D", "C"),
        ),
        (Station("s", "C", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(0.5, ("AB", "BC")),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )
    initial = RouterDouble({("A", "C"): ("AB", "BC")})
    replanner = RouterDouble({("B", "C"): ("BD", "DC")})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=initial,
        replanner=replanner,
    )

    assert tuple(item.edge_id for item in result.traversals_by_truck["v0"]) == (
        "AB",
        "BD",
        "DC",
    )
    assert result.executed_stops_by_truck["v0"][0].edge_ids == (
        "AB",
        "BD",
        "DC",
    )
    assert replanner.calls[0][0:2] == ("B", "C")
    assert replanner.calls[0][2] == frozenset({"AB", "BC"})
    reroute = next(event for event in result.event_log if event.kind == "reroute")
    assert reroute.node_id == "B"
    assert reroute.replacement_edge_ids == ("BD", "DC")


def test_events_none_replays_scenario_calendar() -> None:
    test_scenario = scenario(
        ("A", "B", "D"),
        (edge("AB", "A", "B"), edge("AD", "A", "D"), edge("DB", "D", "B")),
        (Station("s", "B", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(0.0, ("AB",)),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({("A", "B"): ("AB",)}),
        replanner=RouterDouble({("A", "B"): ("AD", "DB")}),
        events=None,
    )

    assert result.executed_stops_by_truck["v0"][0].edge_ids == ("AD", "DB")
    assert tuple(event.kind for event in result.event_log if event.kind == "closure") == (
        "closure",
    )


def test_explicit_events_replace_scenario_calendar() -> None:
    test_scenario = scenario(
        ("A", "B", "D"),
        (edge("AB", "A", "B"), edge("AD", "A", "D"), edge("DB", "D", "B")),
        (Station("s", "B", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(0.5, ("AB",)),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({("A", "B"): ("AB",)}),
        replanner=RouterDouble({("A", "B"): ("AD", "DB")}),
        events=(),
    )

    assert result.executed_stops_by_truck["v0"][0].edge_ids == ("AB",)
    assert not any(event.kind == "closure" for event in result.event_log)


def test_simulation_processes_closure_events_chronologically_and_deterministically() -> None:
    test_scenario = scenario(
        ("A", "B"),
        (
            edge("edge-first", "A", "B"),
            edge("edge-near", "A", "B"),
            edge("edge-late", "A", "B"),
        ),
        (Station("s", "A", available=0, target=0),),
        (Truck("v0", "A", capacity=10, initial_load=0),),
    )
    plan = AllocationPlan(stops_by_truck={}, unresolved_deficit_by_station={})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({}),
        replanner=RouterDouble({}),
        events=(
            ClosureEvent(2.0, ("edge-late",)),
            ClosureEvent(1.0 + 0.5e-9, ("edge-near",)),
            ClosureEvent(1.0, ("edge-first",)),
        ),
    )

    closures = tuple(event for event in result.event_log if event.kind == "closure")
    assert tuple(event.at_minute for event in closures) == (1.0, 1.0 + 0.5e-9, 2.0)
    assert tuple(event.edge_ids for event in closures) == (
        ("edge-first",),
        ("edge-near",),
        ("edge-late",),
    )


def test_replanned_route_export_contains_actual_replacement_edges() -> None:
    test_scenario = scenario(
        ("A", "B", "C", "D"),
        (
            edge("AB", "A", "B"),
            edge("BC", "B", "C"),
            edge("BD", "B", "D"),
            edge("DC", "D", "C"),
        ),
        (Station("s", "C", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(0.5, ("BC",)),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=RouterDouble({("A", "C"): ("AB", "BC")}),
        replanner=RouterDouble({("B", "C"): ("BD", "DC")}),
    )

    assert export_solution(result) == {
        "routes": [
            {
                "truck_id": "v0",
                "stops": [
                    {
                        "station_id": "s",
                        "edge_ids": ["AB", "BD", "DC"],
                        "drop": 1,
                    }
                ],
            }
        ]
    }


def test_closure_during_active_edge_then_unreachable_stop_is_pending() -> None:
    test_scenario = scenario(
        ("A", "B", "C"),
        (edge("AB", "A", "B"), edge("BC", "B", "C")),
        (Station("s", "C", available=0, target=1),),
        (Truck("v0", "A", capacity=10, initial_load=1),),
        events=(ClosureEvent(0.5, ("AB", "BC")),),
    )
    plan = AllocationPlan(
        stops_by_truck={"v0": (StopIntent("s", drop=1),)},
        unresolved_deficit_by_station={"s": 0},
    )
    initial = RouterDouble({("A", "C"): ("AB", "BC")})
    replanner = RouterDouble({("B", "C"): None})

    result = Simulation.run(
        test_scenario,
        plan,
        initial_router=initial,
        replanner=replanner,
    )

    assert tuple(item.edge_id for item in result.traversals_by_truck["v0"]) == ("AB",)
    assert result.traversals_by_truck["v0"][0].arrive_minute == 1
    assert result.executed_stops_by_truck["v0"] == ()
    assert result.pending_stops_by_truck["v0"] == (StopIntent("s", drop=1),)
    assert any("unreachable" in reason for reason in result.failure_reasons)
    assert replanner.calls[0][0:2] == ("B", "C")
    assert not any(event.kind == "reroute" for event in result.event_log)
