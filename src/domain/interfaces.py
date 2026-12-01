"""Shared ports for routing and work allocation."""

from collections.abc import Callable
from typing import Protocol, TypeAlias

from .graph import Graph
from .models import AllocationPlan, CostKind, Path, Period, PlanningInput, Scenario, SimulationResult


class Router(Protocol):
    def find_path(
        self,
        graph: Graph,
        source: str,
        target: str,
        *,
        period: Period,
        closed_edge_ids: frozenset[str],
        cost: CostKind = "minutes",
    ) -> Path | None: ...


class Allocator(Protocol):
    def allocate(self, scenario: PlanningInput, router: Router) -> AllocationPlan: ...


Solver: TypeAlias = Callable[[Scenario], SimulationResult]
