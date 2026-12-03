"""A directed graph indexed by opaque node and edge IDs."""

from collections.abc import Iterable, Mapping
from types import MappingProxyType

from .models import Edge, Node


class Graph:
    def __init__(self, nodes: Iterable[Node], edges: Iterable[Edge]) -> None:
        node_index: dict[str, Node] = {}
        for node in nodes:
            if not node.id or node.id in node_index:
                raise ValueError(f"Invalid or repeated node ID: {node.id!r}")
            node_index[node.id] = node

        edge_index: dict[str, Edge] = {}
        outgoing: dict[str, list[Edge]] = {node_id: [] for node_id in node_index}
        for edge in edges:
            if not edge.id or edge.id in edge_index:
                raise ValueError(f"Invalid or repeated edge ID: {edge.id!r}")
            if (
                edge.from_node_id not in node_index
                or edge.to_node_id not in node_index
                or edge.from_node_id == edge.to_node_id
            ):
                raise ValueError(f"Invalid endpoints on edge {edge.id!r}")
            edge_index[edge.id] = edge
            outgoing[edge.from_node_id].append(edge)

        self.nodes: Mapping[str, Node] = MappingProxyType(node_index)
        self.edges: Mapping[str, Edge] = MappingProxyType(edge_index)
        self._outgoing = {
            node_id: tuple(sorted(roads, key=lambda edge: edge.id))
            for node_id, roads in outgoing.items()
        }

    def outgoing(self, node_id: str) -> tuple[Edge, ...]:
        """Return outgoing edges, in ID order, from a known node."""
        if node_id not in self.nodes:
            raise ValueError(f"Unknown node ID: {node_id!r}")
        return self._outgoing[node_id]

    def edge(self, edge_id: str) -> Edge:
        if edge_id not in self.edges:
            raise ValueError(f"Unknown edge ID: {edge_id!r}")
        return self.edges[edge_id]
