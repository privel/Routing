"""Shared models for directed routing and scooter redistribution."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .graph import Graph

Period = Literal["morning", "daytime", "evening", "night"]
CostKind = Literal["minutes", "distance"]


@dataclass(frozen=True)
class Node:
    id: str
    x_km: float | None = None
    y_km: float | None = None


@dataclass(frozen=True)
class Edge:
    id: str
    from_node_id: str
    to_node_id: str
    distance_km: float
    travel_minutes: Mapping[Period, float]


@dataclass(frozen=True)
class Station:
    id: str
    node_id: str
    available: int
    target: int


@dataclass(frozen=True)
class Truck:
    id: str
    start_node_id: str
    capacity: int
    initial_load: int


@dataclass(frozen=True)
class ClosureEvent:
    at_minute: float
    edge_ids: tuple[str, ...]


@dataclass(frozen=True)
class Scenario:
    id: str
    difficulty: str
    period: Period
    deadline_minutes: float
    graph: Graph
    stations: Mapping[str, Station]
    trucks: Mapping[str, Truck]
    events: tuple[ClosureEvent, ...]


@dataclass(frozen=True)
class PlanningInput:
    """Initial inventory, trucks and observed closures available to the allocator."""

    graph: Graph
    period: Period
    deadline_minutes: float
    stations: Mapping[str, Station]
    trucks: Mapping[str, Truck]
    closed_edge_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Path:
    edge_ids: tuple[str, ...]
    minutes: float
    distance_km: float


@dataclass(frozen=True)
class StopIntent:
    station_id: str
    pickup: int = 0
    drop: int = 0


@dataclass(frozen=True)
class AllocationPlan:
    stops_by_truck: Mapping[str, tuple[StopIntent, ...]]
    unresolved_deficit_by_station: Mapping[str, int]


@dataclass(frozen=True)
class ExecutedStop:
    intent: StopIntent
    edge_ids: tuple[str, ...]
    arrival_minute: float


@dataclass(frozen=True)
class Traversal:
    edge_id: str
    depart_minute: float
    arrive_minute: float


@dataclass(frozen=True)
class SimulationEvent:
    kind: str
    at_minute: float
    truck_id: str | None = None
    node_id: str | None = None
    edge_ids: tuple[str, ...] = ()
    replacement_edge_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SimulationResult:
    executed_stops_by_truck: Mapping[str, tuple[ExecutedStop, ...]]
    final_stock_by_station: Mapping[str, int]
    final_load_by_truck: Mapping[str, int]
    traversals_by_truck: Mapping[str, tuple[Traversal, ...]]
    pending_stops_by_truck: Mapping[str, tuple[StopIntent, ...]]
    event_log: tuple[SimulationEvent, ...]
    failure_reasons: tuple[str, ...]
