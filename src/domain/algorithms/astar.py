"""A* routing with lower bounds from reverse Dijkstra on the original graph."""

from collections import defaultdict
from heapq import heappop, heappush
from math import inf

from ..graph import Graph
from ..models import CostKind, Edge, Path, Period
from .dijkstra import _edge_cost, _find_path, _validate_ids


class AStarRouter:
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
        if source == target:
            return Path((), 0.0, 0.0)
        lower_bounds = _remaining_costs(graph, target, period, cost)
        return _find_path(
            graph, source, target, period, closed_edge_ids, cost, lower_bounds=lower_bounds
        )


def _remaining_costs(
    graph: Graph, target: str, period: Period, cost: CostKind
) -> dict[str, float]:
    """Find distances to the target before closures, by following incoming edges."""
    incoming: dict[str, list[Edge]] = defaultdict(list)
    for edge in graph.edges.values():
        incoming[edge.to_node_id].append(edge)

    remaining = {target: 0.0}
    queue = [(0.0, target)]
    while queue:
        distance, node_id = heappop(queue)
        if distance != remaining[node_id]:
            continue
        for edge in incoming.get(node_id, ()):
            predecessor = edge.from_node_id
            candidate = distance + _edge_cost(edge, period, cost)
            if candidate >= remaining.get(predecessor, inf):
                continue
            remaining[predecessor] = candidate
            heappush(queue, (candidate, predecessor))

    return remaining
