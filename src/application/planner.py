"""Pass the initial scenario state to the selected allocator."""

from ..domain.interfaces import Allocator, Router
from ..domain.models import AllocationPlan, PlanningInput, Scenario


class Planner:
    def plan(self, scenario: Scenario, router: Router, allocator: Allocator) -> AllocationPlan:
        planning_input = PlanningInput(
            graph=scenario.graph,
            period=scenario.period,
            deadline_minutes=scenario.deadline_minutes,
            stations=scenario.stations,
            trucks=scenario.trucks,
        )
        return allocator.allocate(planning_input, router)
