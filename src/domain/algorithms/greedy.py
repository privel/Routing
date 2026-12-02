"""Cost-based assignment of scooter transfers to trucks."""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field

from ..interfaces import Router
from ..models import AllocationPlan, Path, PlanningInput, StopIntent


_DEADLINE_TOLERANCE_MINUTES = 1e-9


@dataclass
class _TruckProjection:
    node_id: str
    # Each transfer picks up and drops the same quantity, restoring this capacity.
    free_capacity: int
    minute: float = 0.0
    stops: list[StopIntent] = field(default_factory=list)


@dataclass(frozen=True, order=True)
class _Transfer:
    km_per_scooter: float
    finish_minute: float
    truck_id: str
    pickup_id: str
    drop_id: str
    quantity: int = field(compare=False)


class GreedyAllocator:
    """Rank feasible transfers by the km per scooter of their fastest paths.

    The router minimizes travel time on each leg. The resulting minutes determine
    feasibility and break score ties before truck, pickup and delivery IDs.
    """

    def allocate(self, scenario: PlanningInput, router: Router) -> AllocationPlan:
        surplus = {
            station.id: station.available - station.target
            for station in scenario.stations.values()
            if station.available > station.target
        }
        deficit = {
            station.id: station.target - station.available
            for station in scenario.stations.values()
            if station.available < station.target
        }
        trucks = {
            truck.id: _TruckProjection(truck.start_node_id, truck.capacity - truck.initial_load)
            for truck in scenario.trucks.values()
        }

        # Traffic, route objective and observed closures are fixed within this call.
        paths: dict[tuple[str, str], Path | None] = {}

        def find_leg(source: str, target: str) -> Path | None:
            key = (source, target)
            if key not in paths:
                paths[key] = router.find_path(
                    scenario.graph,
                    source,
                    target,
                    period=scenario.period,
                    closed_edge_ids=scenario.closed_edge_ids,
                    cost="minutes",
                )
            return paths[key]

        while surplus and deficit:
            transfer = min(
                _feasible_transfers(scenario, trucks, surplus, deficit, find_leg),
                default=None,
            )
            if transfer is None:
                break

            pickup_id, drop_id, quantity = transfer.pickup_id, transfer.drop_id, transfer.quantity
            surplus[pickup_id] -= quantity
            deficit[drop_id] -= quantity
            if surplus[pickup_id] == 0:
                del surplus[pickup_id]
            if deficit[drop_id] == 0:
                del deficit[drop_id]

            truck = trucks[transfer.truck_id]
            truck.stops.append(StopIntent(pickup_id, pickup=quantity))
            truck.stops.append(StopIntent(drop_id, drop=quantity))
            truck.node_id = scenario.stations[drop_id].node_id
            truck.minute = transfer.finish_minute

        return AllocationPlan(
            stops_by_truck={
                truck_id: tuple(truck.stops)
                for truck_id, truck in sorted(trucks.items())
                if truck.stops
            },
            unresolved_deficit_by_station=dict(sorted(deficit.items())),
        )


def _feasible_transfers(
    scenario: PlanningInput,
    trucks: Mapping[str, _TruckProjection],
    surplus: Mapping[str, int],
    deficit: Mapping[str, int],
    find_leg: Callable[[str, str], Path | None],
) -> Iterator[_Transfer]:
    deadline = scenario.deadline_minutes + _DEADLINE_TOLERANCE_MINUTES
    for truck_id, truck in trucks.items():
        if truck.free_capacity <= 0:
            continue
        for pickup_id, available in surplus.items():
            pickup_node = scenario.stations[pickup_id].node_id
            approach = find_leg(truck.node_id, pickup_node)
            if approach is None:
                continue
            pickup_minute = truck.minute + approach.minutes
            if pickup_minute > deadline:
                continue

            for drop_id, needed in deficit.items():
                delivery = find_leg(pickup_node, scenario.stations[drop_id].node_id)
                if delivery is None:
                    continue
                finish_minute = pickup_minute + delivery.minutes
                if finish_minute > deadline:
                    continue

                quantity = min(available, needed, truck.free_capacity)
                yield _Transfer(
                    (approach.distance_km + delivery.distance_km) / quantity,
                    finish_minute,
                    truck_id,
                    pickup_id,
                    drop_id,
                    quantity,
                )
