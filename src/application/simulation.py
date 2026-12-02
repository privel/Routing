"""Deterministic truck execution and online closure replanning."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from math import isfinite

from src.domain.interfaces import Router
from src.domain.models import (
    AllocationPlan,
    ClosureEvent,
    ExecutedStop,
    Scenario,
    SimulationEvent,
    SimulationResult,
    StopIntent,
    Traversal,
)
from src.application.events import EPSILON, ClosureEventDriver


@dataclass
class _TruckState:
    node_id: str
    load: int
    remaining_stops: list[StopIntent]
    active_edge_id: str | None = None
    active_arrival: float = 0.0
    active_depart: float = 0.0
    route_remaining: tuple[str, ...] = ()
    current_stop: StopIntent | None = None
    incoming_edge_ids: list[str] = field(default_factory=list)
    replan_mode: bool = False
    finished: bool = False


class Simulation:
    @staticmethod
    def run(
        scenario: Scenario,
        plan: AllocationPlan,
        *,
        initial_router: Router,
        replanner: Router,
        events: Iterable[ClosureEvent] | None = None,
    ) -> SimulationResult:
        for truck_id in plan.stops_by_truck:
            if truck_id not in scenario.trucks:
                raise ValueError(f"Unknown truck ID: {truck_id}")

        graph = scenario.graph
        event_source = tuple(scenario.events if events is None else events)
        for closure in event_source:
            if not isfinite(closure.at_minute) or closure.at_minute < 0:
                raise ValueError("Closure time must be a finite non-negative minute")
            for edge_id in closure.edge_ids:
                graph.edge(edge_id)
        stock = {station_id: station.available for station_id, station in scenario.stations.items()}

        states: dict[str, _TruckState] = {}
        for truck_id, truck in scenario.trucks.items():
            for intent in plan.stops_by_truck.get(truck_id, ()):
                if intent.station_id not in scenario.stations:
                    raise ValueError(f"Unknown station ID: {intent.station_id}")
                if intent.pickup < 0 or intent.drop < 0:
                    raise ValueError("Stop pickup and drop values must be non-negative")
            states[truck_id] = _TruckState(
                node_id=truck.start_node_id,
                load=truck.initial_load,
                remaining_stops=list(plan.stops_by_truck.get(truck_id, ())),
                incoming_edge_ids=[],
            )

        executed: dict[str, tuple[ExecutedStop, ...]] = {
            truck_id: () for truck_id in scenario.trucks
        }
        traversals: dict[str, tuple[Traversal, ...]] = {
            truck_id: () for truck_id in scenario.trucks
        }
        event_log: list[SimulationEvent] = []
        failure_reasons: list[str] = []
        pending: dict[str, tuple[StopIntent, ...]] = {
            truck_id: () for truck_id in scenario.trucks
        }

        clock = 0.0
        closed = frozenset()
        driver = ClosureEventDriver(event_source)

        def fail(truck_id: str, reason: str) -> None:
            states[truck_id].finished = True
            states[truck_id].active_edge_id = None
            states[truck_id].route_remaining = ()
            states[truck_id].current_stop = None
            states[truck_id].incoming_edge_ids = []
            pending[truck_id] = tuple(states[truck_id].remaining_stops)
            message = f"{truck_id}: {reason}"
            if message not in failure_reasons:
                failure_reasons.append(message)
            event_log.append(
                SimulationEvent(
                    kind="failure",
                    at_minute=clock,
                    truck_id=truck_id,
                    node_id=states[truck_id].node_id,
                )
            )

        def execute_stop(truck_id: str, intent: StopIntent) -> bool:
            station = scenario.stations[intent.station_id]
            state = states[truck_id]

            if stock[intent.station_id] + intent.drop < intent.pickup:
                fail(truck_id, f"insufficient stock at station {intent.station_id}")
                return False
            if state.load < intent.drop:
                fail(truck_id, f"drop exceeds cargo for truck {truck_id}")
                return False
            if state.load - intent.drop + intent.pickup > scenario.trucks[truck_id].capacity:
                fail(truck_id, f"pickup exceeds capacity for truck {truck_id}")
                return False

            stock[intent.station_id] = stock[intent.station_id] + intent.drop - intent.pickup
            state.load = state.load - intent.drop + intent.pickup

            executed_stop = ExecutedStop(
                intent=intent,
                edge_ids=tuple(state.incoming_edge_ids),
                arrival_minute=clock,
            )
            executed[truck_id] = executed[truck_id] + (executed_stop,)
            state.incoming_edge_ids = []
            state.remaining_stops.pop(0)
            state.current_stop = None
            event_log.append(
                SimulationEvent(
                    kind="stop",
                    at_minute=clock,
                    truck_id=truck_id,
                    node_id=state.node_id,
                )
            )
            return True

        def route_to_stop(truck_id: str, intent: StopIntent) -> bool:
            nonlocal closed
            state = states[truck_id]
            target_node_id = scenario.stations[intent.station_id].node_id

            if state.node_id == target_node_id:
                state.current_stop = intent
                return execute_stop(truck_id, intent)

            state.current_stop = intent
            router = replanner if state.replan_mode else initial_router
            path = router.find_path(
                graph,
                state.node_id,
                target_node_id,
                period=scenario.period,
                closed_edge_ids=closed,
                cost="minutes",
            )
            if path is None:
                if state.replan_mode:
                    event_log.append(
                        SimulationEvent(
                            kind="replan",
                            at_minute=clock,
                            truck_id=truck_id,
                            node_id=state.node_id,
                            edge_ids=tuple(sorted(closed)),
                            replacement_edge_ids=(),
                        )
                    )
                fail(truck_id, f"stop {intent.station_id} unreachable")
                return False

            if not path.edge_ids:
                fail(truck_id, f"router returned no path from {state.node_id} to {target_node_id}")
                return False

            if state.replan_mode:
                event_log.append(
                    SimulationEvent(
                        kind="replan",
                        at_minute=clock,
                        truck_id=truck_id,
                        node_id=state.node_id,
                        edge_ids=tuple(sorted(closed)),
                        replacement_edge_ids=tuple(path.edge_ids),
                    )
                )

            route_source = state.node_id
            state.route_remaining = path.edge_ids
            if any(edge_id in closed for edge_id in path.edge_ids):
                return replan_current_stop(truck_id)
            for edge_id in path.edge_ids:
                edge = graph.edge(edge_id)
                if edge.from_node_id != route_source:
                    raise ValueError(f"Router returned disconnected edge {edge_id}")
                route_source = edge.to_node_id

            if route_source != target_node_id:
                raise ValueError("Router returned a path with the wrong target")

            state.route_remaining = path.edge_ids
            state.incoming_edge_ids = []
            return start_next_edge(truck_id)

        def start_next_edge(truck_id: str) -> bool:
            nonlocal closed
            state = states[truck_id]
            if state.finished or not state.route_remaining:
                return False

            edge_id = state.route_remaining[0]
            edge = graph.edge(edge_id)
            if edge.id in closed:
                return replan_current_stop(truck_id)

            arrive = clock + edge.travel_minutes[scenario.period]
            if arrive > scenario.deadline_minutes + EPSILON:
                fail(truck_id, f"deadline prevents arrival for stop {state.current_stop.station_id if state.current_stop else 'unknown'}")
                return False

            state.active_edge_id = edge_id
            state.active_arrival = arrive
            state.active_depart = clock
            state.route_remaining = state.route_remaining[1:]
            return True

        def replan_current_stop(truck_id: str) -> bool:
            nonlocal closed
            state = states[truck_id]
            intent = state.current_stop
            if intent is None:
                return False

            target_node_id = scenario.stations[intent.station_id].node_id
            old_edges = state.route_remaining
            path = replanner.find_path(
                graph,
                state.node_id,
                target_node_id,
                period=scenario.period,
                closed_edge_ids=closed,
                cost="minutes",
            )
            state.replan_mode = True

            if path is None:
                event_log.append(
                    SimulationEvent(
                        kind="replan",
                        at_minute=clock,
                        truck_id=truck_id,
                        node_id=state.node_id,
                        edge_ids=tuple(old_edges),
                        replacement_edge_ids=(),
                    )
                )
                fail(truck_id, f"stop {intent.station_id} unreachable after closure")
                return False

            if not path.edge_ids:
                fail(truck_id, f"stop {intent.station_id} unreachable after closure")
                return False

            route_source = state.node_id
            for edge_id in path.edge_ids:
                edge = graph.edge(edge_id)
                if edge.id in closed:
                    fail(truck_id, f"A* returned closed edge {edge_id}")
                    return False
                if edge.from_node_id != route_source:
                    raise ValueError(f"A* returned disconnected edge {edge_id}")
                route_source = edge.to_node_id
            if route_source != target_node_id:
                raise ValueError("A* returned a path with the wrong target")

            event_log.append(
                SimulationEvent(
                    kind="replan",
                    at_minute=clock,
                    truck_id=truck_id,
                    node_id=state.node_id,
                    edge_ids=tuple(old_edges),
                    replacement_edge_ids=tuple(path.edge_ids),
                )
            )
            state.route_remaining = path.edge_ids
            return start_next_edge(truck_id)

        def process_idle_trucks() -> None:
            for truck_id in sorted(states):
                state = states[truck_id]
                if state.finished or state.active_edge_id is not None:
                    continue
                if state.remaining_stops:
                    intent = state.remaining_stops[0]
                    route_to_stop(truck_id, intent)
                else:
                    state.finished = True

        while True:
            closed, due_events = driver.apply_due(clock, closed)
            for event in due_events:
                event_log.append(
                    SimulationEvent(
                        kind="closure",
                        at_minute=event.at_minute,
                        edge_ids=tuple(event.edge_ids),
                    )
                )
                for state in states.values():
                    state.replan_mode = True

            arrivals = sorted(
                (
                    truck_id
                    for truck_id, state in states.items()
                    if state.active_edge_id is not None
                    and abs(state.active_arrival - clock) <= EPSILON
                ),
            )
            for truck_id in arrivals:
                state = states[truck_id]
                edge_id = state.active_edge_id
                if edge_id is None:
                    continue
                edge = graph.edge(edge_id)
                state.active_edge_id = None
                state.node_id = edge.to_node_id
                traversals[truck_id] = traversals[truck_id] + (
                    Traversal(
                        edge_id=edge_id,
                        depart_minute=state.active_depart,
                        arrive_minute=clock,
                    ),
                )
                state.incoming_edge_ids.append(edge_id)

                if state.route_remaining:
                    if any(edge_id in closed for edge_id in state.route_remaining):
                        replan_current_stop(truck_id)
                    else:
                        start_next_edge(truck_id)
                elif state.current_stop is not None:
                    target_node_id = scenario.stations[state.current_stop.station_id].node_id
                    if state.node_id != target_node_id:
                        fail(truck_id, f"stop {state.current_stop.station_id} is not reachable")
                    else:
                        execute_stop(truck_id, state.current_stop)
                else:
                    state.finished = True

            process_idle_trucks()

            active_arrivals = [
                state.active_arrival
                for state in states.values()
                if state.active_edge_id is not None
                and state.active_arrival > clock + EPSILON
            ]
            next_closure = driver.next_minute()
            candidates = active_arrivals
            if next_closure is not None and next_closure > clock + EPSILON:
                candidates.append(next_closure)

            if not candidates:
                break

            next_minute = min(candidates)
            if next_minute > scenario.deadline_minutes + EPSILON:
                for truck_id, state in states.items():
                    if not state.finished:
                        state.finished = True
                        if state.remaining_stops:
                            pending[truck_id] = tuple(state.remaining_stops)
                            fail(truck_id, "scenario deadline exceeded")
                break
            clock = next_minute

        for truck_id, state in states.items():
            if state.active_edge_id is not None:
                state.finished = True
            if state.remaining_stops:
                pending[truck_id] = tuple(state.remaining_stops)
                if not state.finished:
                    fail(truck_id, "simulation ended with unfinished work")
            elif pending[truck_id] == ():
                pending[truck_id] = ()

        return SimulationResult(
            executed_stops_by_truck=executed,
            final_stock_by_station=stock,
            final_load_by_truck={
                truck_id: state.load for truck_id, state in states.items()
            },
            traversals_by_truck=traversals,
            pending_stops_by_truck=pending,
            event_log=tuple(event_log),
            failure_reasons=tuple(failure_reasons),
        )


def run(
    scenario: Scenario,
    plan: AllocationPlan,
    *,
    initial_router: Router,
    replanner: Router,
    events: Iterable[ClosureEvent] | None = None,
) -> SimulationResult:
    return Simulation.run(
        scenario,
        plan,
        initial_router=initial_router,
        replanner=replanner,
        events=events,
    )
