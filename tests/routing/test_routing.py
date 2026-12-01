"""Verify routing strategies against the same directed road snapshots."""

import pytest

from src.domain.algorithms.astar import AStarRouter
from src.domain.algorithms.dijkstra import DijkstraRouter
from src.domain.graph import Graph
from src.domain.interfaces import Router
from src.domain.models import CostKind, Edge, Node, Path, Period


def road(
    edge_id: str,
    source: str,
    target: str,
    distance: float,
    morning: float,
    daytime: float | None = None,
) -> Edge:
    return Edge(
        edge_id,
        source,
        target,
        distance,
        {
            "morning": morning,
            "daytime": morning if daytime is None else daytime,
            "evening": morning,
            "night": morning,
        },
    )


@pytest.fixture
def graph() -> Graph:
    return Graph(
        [Node(node_id) for node_id in ("A", "B", "C", "D", "X")],
        [
            road("ab-slow", "A", "B", 3, 5, 9),
            road("ab-fast", "A", "B", 3, 2, 8),
            road("bd", "B", "D", 2, 2, 8),
            road("ac", "A", "C", 1, 3),
            road("cd", "C", "D", 1, 3),
            road("ba", "B", "A", 4, 7),
        ],
    )


@pytest.fixture(params=[DijkstraRouter, AStarRouter])
def router(request: pytest.FixtureRequest) -> Router:
    return request.param()


@pytest.mark.parametrize(
    ("period", "cost", "closed", "expected"),
    [
        ("morning", "minutes", frozenset(), Path(("ab-fast", "bd"), 4, 5)),
        ("daytime", "minutes", frozenset(), Path(("ac", "cd"), 6, 2)),
        ("morning", "distance", frozenset(), Path(("ac", "cd"), 6, 2)),
        ("morning", "minutes", frozenset({"ab-fast"}), Path(("ac", "cd"), 6, 2)),
        ("morning", "minutes", frozenset({"ab-fast", "cd"}), Path(("ab-slow", "bd"), 7, 5)),
        ("morning", "distance", frozenset({"cd"}), Path(("ab-fast", "bd"), 4, 5)),
    ],
)
def test_strategies_return_the_optimal_path_and_both_totals_without_coordinates(
    router: Router, graph: Graph, period: Period, cost: CostKind, closed: frozenset[str], expected: Path
) -> None:
    path = router.find_path(graph, "A", "D", period=period, closed_edge_ids=closed, cost=cost)

    assert path == expected
    assert path is not None
    node_id = "A"
    for edge_id in path.edge_ids:
        edge = graph.edge(edge_id)
        assert edge_id not in closed
        assert edge.from_node_id == node_id
        node_id = edge.to_node_id
    assert node_id == "D"


def test_default_objective_and_closure_keep_reverse_direction_open(router: Router, graph: Graph) -> None:
    assert router.find_path(graph, "A", "B", period="morning", closed_edge_ids=frozenset()) == Path(
        ("ab-fast",), 2, 3
    )
    assert router.find_path(graph, "B", "A", period="morning", closed_edge_ids=frozenset({"ab-fast"})) == Path(
        ("ba",), 7, 4
    )


@pytest.mark.parametrize(
    ("source", "target", "closed"),
    [
        ("D", "A", frozenset()),
        ("A", "X", frozenset()),
        ("X", "D", frozenset()),
        ("A", "D", frozenset({"bd", "cd"})),
    ],
)
def test_returns_none_for_unreachable_targets(
    router: Router, graph: Graph, source: str, target: str, closed: frozenset[str]
) -> None:
    assert router.find_path(graph, source, target, period="morning", closed_edge_ids=closed) is None


def test_same_node_returns_empty_path_even_for_an_isolated_node(router: Router, graph: Graph) -> None:
    assert router.find_path(graph, "X", "X", period="morning", closed_edge_ids=frozenset()) == Path((), 0, 0)


@pytest.mark.parametrize(
    ("source", "target", "closed", "message"),
    [
        ("unknown", "D", frozenset(), "Unknown node"),
        ("A", "unknown", frozenset(), "Unknown node"),
        ("unknown", "unknown", frozenset(), "Unknown node"),
        ("A", "A", frozenset({"unknown"}), "Unknown edge"),
    ],
)
def test_rejects_unknown_ids(
    router: Router, graph: Graph, source: str, target: str, closed: frozenset[str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        router.find_path(graph, source, target, period="morning", closed_edge_ids=closed)


def test_equal_cost_routes_use_stable_node_and_edge_ids(router: Router) -> None:
    nodes = [Node(node_id) for node_id in ("A", "B", "C", "D")]
    edges = [
        road("ac", "A", "C", 1, 1),
        road("ab-2", "A", "B", 2, 1),
        road("ab-1", "A", "B", 1, 1),
        road("bd", "B", "D", 1, 1),
        road("cd", "C", "D", 1, 1),
    ]
    for network in (Graph(nodes, edges), Graph(reversed(nodes), reversed(edges))):
        path = router.find_path(network, "A", "D", period="morning", closed_edge_ids=frozenset())
        assert path == Path(("ab-1", "bd"), 2, 2)
