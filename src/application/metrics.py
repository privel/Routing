"""Metrics derived from completed traversals and visits."""

from dataclasses import dataclass
from math import fsum

from src.domain.graph import Graph
from src.domain.models import SimulationResult


@dataclass(frozen=True)
class SimulationMetrics:
    distance_km: float
    makespan_minutes: float
    reroute_count: int
    pending_stops: int


def collect_metrics(result: SimulationResult, *, graph: Graph) -> SimulationMetrics:
    """The graph supplies the distances referenced by the traversal edge IDs."""
    traversals = [item for legs in result.traversals_by_truck.values() for item in legs]
    arrivals = [item.arrive_minute for item in traversals]
    arrivals.extend(
        item.arrival_minute for stops in result.executed_stops_by_truck.values() for item in stops
    )
    return SimulationMetrics(
        distance_km=fsum(graph.edge(item.edge_id).distance_km for item in traversals),
        makespan_minutes=max(arrivals, default=0.0),
        reroute_count=sum(event.kind == "reroute" for event in result.event_log),
        pending_stops=sum(map(len, result.pending_stops_by_truck.values())),
    )
