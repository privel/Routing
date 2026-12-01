"""Read benchmark v2 scenarios and export explicitly executed routes."""

from __future__ import annotations

import json
from math import isfinite
from pathlib import Path
from typing import Any, cast

from src.domain.graph import Graph
from src.domain.models import ClosureEvent, Edge, Node, Period, Scenario, SimulationResult, Station, Truck

_PERIOD_LIMITS: dict[Period, int] = {
    "morning": 180,
    "daytime": 420,
    "evening": 300,
    "night": 540,
}


def _identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _count(value: object, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return value


def _number(value: object, label: str, *, positive: bool = False) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{label} must be a finite number")
    number = float(value)
    if not isfinite(number) or (positive and number <= 0):
        qualifier = "positive finite" if positive else "finite"
        raise ValueError(f"{label} must be a {qualifier} number")
    return number


def _coordinate(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    return None if value is None else _number(value, key)


def _records(case: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = case[key]
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"{key} must be a list of objects")
    return rows


def _read_edge(row: dict[str, Any]) -> Edge:
    edge_id = _identifier(row["id"], "edge ID")
    weights = row["travel_minutes"]
    if not isinstance(weights, dict) or set(weights) != set(_PERIOD_LIMITS):
        raise ValueError(f"Edge {edge_id!r} must have weights for all four periods")
    return Edge(
        edge_id,
        _identifier(row["from"], "edge source"),
        _identifier(row["to"], "edge destination"),
        _number(row["distance_km"], "distance_km", positive=True),
        {
            period: _number(weights[period], f"travel_minutes.{period}", positive=True)
            for period in _PERIOD_LIMITS
        },
    )


def _read_stations(rows: list[dict[str, Any]], graph: Graph) -> dict[str, Station]:
    stations: dict[str, Station] = {}
    for row in rows:
        station_id = _identifier(row["id"], "station ID")
        node_id = _identifier(row["node_id"], "station node ID")
        if station_id in stations or node_id not in graph.nodes:
            raise ValueError(f"Repeated station or unknown node for station {station_id!r}")
        stations[station_id] = Station(
            station_id, node_id, _count(row["available"], "available"), _count(row["target"], "target")
        )

    stock = sum(station.available for station in stations.values())
    if not 150 <= stock <= 200 or stock != sum(station.target for station in stations.values()):
        raise ValueError("Expected 150–200 scooters and matching stock and target totals")
    return stations


def _read_trucks(rows: list[dict[str, Any]], graph: Graph) -> dict[str, Truck]:
    if not 2 <= len(rows) <= 5:
        raise ValueError("Expected 2–5 trucks")

    trucks: dict[str, Truck] = {}
    for row in rows:
        truck_id = _identifier(row["id"], "truck ID")
        node_id = _identifier(row["start_node_id"], "truck start node ID")
        capacity = _count(row["capacity"], "capacity")
        initial_load = _count(row["initial_load"], "initial_load")
        if truck_id in trucks or node_id not in graph.nodes or capacity != 10 or initial_load != 0:
            raise ValueError(f"Expected a unique, initially empty truck with capacity 10: {truck_id!r}")
        trucks[truck_id] = Truck(truck_id, node_id, capacity, initial_load)
    return trucks


def _read_events(rows: list[dict[str, Any]], graph: Graph, deadline: float) -> tuple[ClosureEvent, ...]:
    events = []
    for row in rows:
        minute = _number(row["at_minute"], "closure time", positive=True)
        ids = row["edge_ids"]
        if minute >= deadline or not isinstance(ids, list) or not ids:
            raise ValueError("Expected a non-empty road closure before the deadline")
        edge_ids = tuple(_identifier(edge_id, "closed edge ID") for edge_id in ids)
        if len(set(edge_ids)) != len(edge_ids) or any(edge_id not in graph.edges for edge_id in edge_ids):
            raise ValueError("Road closure contains an unknown or repeated edge ID")
        events.append(ClosureEvent(minute, edge_ids))
    return tuple(sorted(events, key=lambda event: event.at_minute))


def load_case(path: Path) -> Scenario:
    """Load a case from the official v2 weekday format."""
    with path.open(encoding="utf-8-sig") as source:
        case = json.load(source)
    if not isinstance(case, dict):
        raise ValueError("Expected a benchmark case object")

    try:
        if case["version"] != 2 or case["distance_model"] != "weighted_graph":
            raise ValueError("Expected a version 2 weighted graph case")
        period_key = _identifier(case["period"], "period")
        if period_key not in _PERIOD_LIMITS or case["day_type"] != "weekday":
            raise ValueError("Expected a valid weekday period")
        period = cast(Period, period_key)
        deadline = _number(case["deadline_minutes"], "deadline", positive=True)
        if deadline > _PERIOD_LIMITS[period]:
            raise ValueError("Deadline runs past the next period")

        graph = Graph(
            (
                Node(_identifier(row["id"], "node ID"), _coordinate(row, "x_km"), _coordinate(row, "y_km"))
                for row in _records(case, "nodes")
            ),
            (_read_edge(row) for row in _records(case, "edges")),
        )
        return Scenario(
            _identifier(case["id"], "case ID"),
            _identifier(case["difficulty"], "difficulty"),
            period,
            deadline,
            graph,
            _read_stations(_records(case, "stations"), graph),
            _read_trucks(_records(case, "trucks"), graph),
            _read_events(_records(case, "events"), graph, deadline),
        )
    except KeyError as error:
        raise ValueError(f"Missing benchmark field: {error.args[0]}") from error
    except OverflowError as error:
        raise ValueError("Benchmark number is outside the supported numeric range") from error


def export_solution(result: SimulationResult) -> dict[str, object]:
    """Serialize visited stops with the actual incoming edge IDs."""
    routes = []
    for truck_id in sorted(result.executed_stops_by_truck):
        _identifier(truck_id, "truck ID")
        stops = []
        for executed in result.executed_stops_by_truck[truck_id]:
            intent = executed.intent
            if not isinstance(executed.edge_ids, (list, tuple)):
                raise ValueError("Each executed stop must have an explicit edge sequence")
            stop: dict[str, object] = {
                "station_id": _identifier(intent.station_id, "station ID"),
                "edge_ids": [_identifier(edge_id, "edge ID") for edge_id in executed.edge_ids],
            }
            pickup = _count(intent.pickup, "pickup")
            drop = _count(intent.drop, "drop")
            if pickup:
                stop["pickup"] = pickup
            if drop:
                stop["drop"] = drop
            stops.append(stop)
        if stops:
            routes.append({"truck_id": truck_id, "stops": stops})
    return {"routes": routes}
