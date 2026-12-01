"""Dijkstra routing and the forward search shared with A*."""

from collections.abc import Mapping
from heapq import heappop, heappush
from math import inf

from ..graph import Graph
from ..models import CostKind, Edge, Path, Period


class DijkstraRouter:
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
        _validate_ids(graph, source, target, closed_edge_ids)
        return _find_path(graph, source, target, period, closed_edge_ids, cost)


def _validate_ids(
    graph: Graph, source: str, target: str, closed_edge_ids: frozenset[str]
) -> None:
    for node_id in (source, target):
        if node_id not in graph.nodes:
            raise ValueError(f"Unknown node ID: {node_id!r}")
    for edge_id in sorted(closed_edge_ids):
        graph.edge(edge_id)


def _edge_cost(edge: Edge, period: Period, cost: CostKind) -> float:
    return edge.distance_km if cost == "distance" else edge.travel_minutes[period]


def _find_path(
    graph: Graph,
    source: str,
    target: str,
    period: Period,
    closed_edge_ids: frozenset[str],
    cost: CostKind,
    *,
    lower_bounds: Mapping[str, float] | None = None,
) -> Path | None:
    # A complete reverse search can prove that some nodes cannot reach the target.
    if lower_bounds is not None and source not in lower_bounds:
        return None

    best_cost = {source: 0.0}
    previous_edge: dict[str, Edge] = {}
    priority = 0.0 if lower_bounds is None else lower_bounds[source]
    queue = [(priority, source, 0.0)]

    while queue:
        _, node_id, spent = heappop(queue)
        if spent != best_cost[node_id]:
            continue
        if node_id == target:
            return _reconstruct_path(source, target, previous_edge, period)

        for edge in graph.outgoing(node_id):
            neighbor = edge.to_node_id
            if edge.id in closed_edge_ids:
                continue
            if lower_bounds is not None and neighbor not in lower_bounds:
                continue
            candidate = spent + _edge_cost(edge, period, cost)
            if candidate >= best_cost.get(neighbor, inf):
                continue

            best_cost[neighbor] = candidate
            previous_edge[neighbor] = edge
            estimate = 0.0 if lower_bounds is None else lower_bounds[neighbor]
            # Node IDs break equal priorities. Graph.outgoing orders parallel edges by ID.
            heappush(queue, (candidate + estimate, neighbor, candidate))

    return None


def _reconstruct_path(
    source: str, target: str, previous_edge: dict[str, Edge], period: Period
) -> Path:
    edges: list[Edge] = []
    node_id = target
    while node_id != source:
        edge = previous_edge[node_id]
        edges.append(edge)
        node_id = edge.from_node_id
    edges.reverse()

    return Path(
        edge_ids=tuple(edge.id for edge in edges),
        minutes=sum((edge.travel_minutes[period] for edge in edges), 0.0),
        distance_km=sum((edge.distance_km for edge in edges), 0.0),
    )
