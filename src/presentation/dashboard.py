"""Display allocation, completed routes, and closures for a benchmark case."""

from __future__ import annotations

import json
from dataclasses import dataclass
from math import cos, nextafter, sin, tau
from pathlib import Path
from time import monotonic
from typing import Any

from src.application.metrics import collect_metrics
from src.domain.models import AllocationPlan, ClosureEvent, Scenario, SimulationResult
from src.infrastructure.benchmark_runner import EvaluationReport


@dataclass(frozen=True)
class DashboardRun:
    method: str
    distance_km: float
    makespan_minutes: float
    unmet_target: int
    reroute_count: int
    plan: list[dict[str, Any]]
    visits: list[dict[str, Any]]
    traversals: list[dict[str, Any]]
    events: list[dict[str, Any]]
    final_stock: dict[str, int]
    diagnostics: list[str]


def _plan_rows(stops_by_truck: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"Truck": truck, "Stop": index, "Station": stop["station_id"],
         "Pickup": stop.get("pickup", 0), "Drop": stop.get("drop", 0)}
        for truck, stops in sorted(stops_by_truck.items())
        for index, stop in enumerate(stops, 1)
    ]


def _event(minute: float, kind: str, edges: tuple[str, ...], truck: str = "",
           node: str = "", replacement: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"Minute": minute, "Event": kind, "Truck": truck, "Node": node,
            "Edges": ", ".join(edges), "Replacement": ", ".join(replacement)}


def project_view(scenario: Scenario, plan: AllocationPlan, result: SimulationResult) -> DashboardRun:
    metrics = collect_metrics(result, graph=scenario.graph)
    stock = dict(result.final_stock_by_station)
    events = [
        _event(e.at_minute, e.kind, e.edge_ids, e.truck_id or "", e.node_id or "", e.replacement_edge_ids)
        for e in result.event_log
    ]
    diagnostics = list(result.failure_reasons)
    diagnostics.extend(f"{truck}: {len(stops)} pending stops"
                       for truck, stops in result.pending_stops_by_truck.items() if stops)
    diagnostics.extend(f"{station}: {count} unallocated"
                       for station, count in plan.unresolved_deficit_by_station.items() if count)
    return DashboardRun(
        "Project simulation", metrics.distance_km, metrics.makespan_minutes,
        sum(max(0, station.target - stock[station.id]) for station in scenario.stations.values()),
        metrics.reroute_count,
        _plan_rows({
            truck: [{"station_id": s.station_id, "pickup": s.pickup, "drop": s.drop} for s in stops]
            for truck, stops in plan.stops_by_truck.items()
        }),
        [
            {"Truck": truck, "Station": stop.intent.station_id, "Arrival (min)": stop.arrival_minute,
             "Pickup": stop.intent.pickup, "Drop": stop.intent.drop, "Edges": ", ".join(stop.edge_ids)}
            for truck, stops in sorted(result.executed_stops_by_truck.items()) for stop in stops
        ],
        [
            {"Truck": truck, "Edge": leg.edge_id, "Departure (min)": leg.depart_minute,
             "Arrival (min)": leg.arrive_minute}
            for truck, legs in sorted(result.traversals_by_truck.items()) for leg in legs
        ],
        events, stock, diagnostics,
    )


def baseline_view(scenario: Scenario, solution: dict[str, Any], report: EvaluationReport) -> DashboardRun:
    visits, traversals, diagnostics = [], [], []
    events = [_event(e.at_minute, "Scheduled closure", e.edge_ids) for e in scenario.events]
    for route in sorted(report.trace["routes"], key=lambda item: item["truck_id"]):
        truck, offset = route["truck_id"], 0
        for stop in route["visits"]:
            end = stop["edges_traversed"]
            visits.append({
                "Truck": truck, "Station": stop["station_id"], "Arrival (min)": stop["at_minute"],
                "Pickup": stop["pickup"], "Drop": stop["drop"],
                "Edges": ", ".join(route["edge_ids"][offset:end]),
            })
            offset = end
        traversals.extend(
            {"Truck": truck, "Edge": leg["edge_id"], "Departure (min)": leg["depart_minute"],
             "Arrival (min)": leg["arrive_minute"]} for leg in route["traversals"]
        )
        events.extend(
            _event(e["at_minute"], "Evaluator reroute", tuple(e["closed_edge_ids"]), truck,
                   e["node_id"], tuple(e["new_edge_ids"] or ())) for e in route["reroutes"]
        )
        diagnostics.extend(f"{truck}: unserved station {station}" for station in route["unserved_stops"])
    return DashboardRun(
        "Official Greedy + evaluator routing", report.distance_km, report.makespan_minutes,
        report.unmet_target, report.reroute_count,
        _plan_rows({route["truck_id"]: route["stops"] for route in solution["routes"]}),
        visits, traversals, sorted(events, key=lambda row: row["Minute"]),
        report.trace["final_stock"], diagnostics,
    )


def positions(scenario: Scenario) -> dict[str, tuple[float, float]]:
    nodes = sorted(scenario.graph.nodes.values(), key=lambda node: node.id)
    if all(node.x_km is not None and node.y_km is not None for node in nodes):
        return {node.id: (node.x_km, node.y_km) for node in nodes}
    return {node.id: (cos(tau * i / len(nodes)), sin(tau * i / len(nodes))) for i, node in enumerate(nodes)}


def network_chart(scenario: Scenario, run: DashboardRun, closed: set[str], minute: float) -> Any:
    import plotly.graph_objects as go

    xy = positions(scenario)
    chart = go.Figure()

    def roads(edge_ids: list[str], name: str, color: str, width: int, dash: str = "solid") -> None:
        if not edge_ids:
            return
        xs, ys, labels = [], [], []
        for edge_id in edge_ids:
            edge = scenario.graph.edge(edge_id)
            start, end = xy[edge.from_node_id], xy[edge.to_node_id]
            xs.extend((start[0], end[0], None))
            ys.extend((start[1], end[1], None))
            labels.extend((edge_id, edge_id, None))
        chart.add_scatter(x=xs, y=ys, text=labels, mode="lines", name=name,
                          hovertemplate="%{text}<extra>%{fullData.name}</extra>",
                          line={"color": color, "width": width, "dash": dash})

    roads(list(scenario.graph.edges), "Roads", "#a9b5c3", 1)
    palette = ("#007e69", "#6750a4", "#025cc4", "#a96608", "#c13680")
    for color, truck in zip(palette, sorted(scenario.trucks)):
        traversed = [leg["Edge"] for leg in run.traversals
                     if leg["Truck"] == truck and leg["Departure (min)"] <= minute + 1e-9]
        roads(traversed, truck, color, 4)
    roads(sorted(closed), "Closed roads", "#c33743", 3, "dot")

    stock = {station.id: station.available for station in scenario.stations.values()}
    loads = {truck.id: truck.initial_load for truck in scenario.trucks.values()}
    for visit in run.visits:
        if visit["Arrival (min)"] <= minute + 1e-9:
            transferred = visit["Pickup"] - visit["Drop"]
            stock[visit["Station"]] -= transferred
            loads[visit["Truck"]] += transferred

    stations = sorted(scenario.stations.values(), key=lambda station: station.id)
    if stations:
        xs, ys = zip(*(xy[station.node_id] for station in stations))
        chart.add_scatter(x=xs, y=ys, mode="markers+text", name="Stations",
                          text=[f"{s.id} · {stock[s.id]}/{s.target}" for s in stations], textposition="top center",
                          marker={"size": 10, "color": "#142b42"},
                          hovertext=[f"{s.id} · current {stock[s.id]} · start {s.available} · target {s.target}" for s in stations],
                          hoverinfo="text")
    truck_x, truck_y, truck_ids = [], [], []
    for truck in sorted(scenario.trucks.values(), key=lambda item: item.id):
        position = xy[truck.start_node_id]
        for leg in run.traversals:
            if leg["Truck"] != truck.id or leg["Departure (min)"] > minute:
                continue
            edge = scenario.graph.edge(leg["Edge"])
            source, target = xy[edge.from_node_id], xy[edge.to_node_id]
            elapsed = minute - leg["Departure (min)"]
            duration = leg["Arrival (min)"] - leg["Departure (min)"]
            ratio = min(1.0, elapsed / duration) if duration > 0 else 1.0
            position = tuple(a + (b - a) * ratio for a, b in zip(source, target, strict=True))
        truck_x.append(position[0])
        truck_y.append(position[1])
        truck_ids.append(f"{truck.id} · load {loads[truck.id]}")
    chart.add_scatter(x=truck_x, y=truck_y, mode="markers+text", name="Trucks", text=truck_ids,
                      textposition="bottom center", marker={"size": 12, "symbol": "diamond",
                                                            "color": "#e38e23"})
    chart.update_layout(height=510, margin={"l": 8, "r": 8, "t": 8, "b": 8},
                        legend={"orientation": "h", "y": -0.02})
    chart.update_xaxes(visible=False)
    chart.update_yaxes(visible=False, scaleanchor="x", scaleratio=1)
    return chart


@dataclass
class _Playback:
    minute: float
    speed: float
    last_tick: float | None = None

    def advance(self, now: float, maximum: float) -> None:
        if self.last_tick is not None:
            self.minute = min(maximum, self.minute + (now - self.last_tick) * self.speed)
            self.last_tick = now if self.minute < maximum else None


def _show_playback(
    scenario: Scenario, run: DashboardRun, events: tuple[ClosureEvent, ...] | None,
) -> None:
    import streamlit as st

    maximum = max(run.makespan_minutes, *(float(e["Minute"]) for e in run.events), 0.1)
    schedule = scenario.events if events is None else events
    run_key = (scenario.id, run.method, events, maximum)
    state = st.session_state
    if state.get("playback_run") != run_key:
        state["playback_run"] = run_key
        state["playback"] = _Playback(maximum, state.get("playback_speed", 1.0))
    playback: _Playback = state["playback"]

    def toggle_playback() -> None:
        now = monotonic()
        if playback.last_tick is not None:
            playback.advance(now, maximum)
            playback.last_tick = None
        else:
            if playback.minute >= maximum:
                playback.minute = 0.0
            playback.last_tick = now

    def change_speed() -> None:
        playback.advance(monotonic(), maximum)
        playback.speed = state["playback_speed"]

    def seek() -> None:
        playback.minute = state["playback_minute"]

    tick_interval = 0.2 if playback.last_tick is not None else None

    @st.fragment(run_every=tick_interval)
    def render() -> None:
        playback.advance(monotonic(), maximum)
        playing = playback.last_tick is not None
        if playing != (tick_interval is not None):
            st.rerun()  # Register or clear the timer when playback starts or stops.

        # Keep timer-driven slider updates separate from manual seeks.
        slider_key = "playback_progress" if playing else "playback_minute"
        if state.get(slider_key) != playback.minute:
            state[slider_key] = playback.minute
        button, speed, timeline = st.columns((2, 2, 8), vertical_alignment="bottom")
        button.button(
            "Pause" if playing else "Play", key="playback_toggle",
            on_click=toggle_playback, width="stretch",
        )
        speed.selectbox(
            "Speed", (1.0, 0.5, 2.0, 4.0, 8.0), format_func=lambda value: f"{value:g}×",
            key="playback_speed", on_change=change_speed,
        )
        timeline.slider(
            "Playback minute", 0.0, maximum, step=min(maximum, 0.1),
            key=slider_key, disabled=playing, on_change=None if playing else seek,
        )
        closed = {edge for event in schedule if event.at_minute <= playback.minute + 1e-9
                  for edge in event.edge_ids}
        st.plotly_chart(network_chart(scenario, run, closed, playback.minute), width="stretch")

    render()


def show_dashboard(benchmark_dir: Path, summary_path: Path, *, project: Any, import_error: str) -> None:
    import streamlit as st

    from src.infrastructure.benchmark_adapter import load_case
    from src.infrastructure.benchmark_runner import run_evaluation

    st.set_page_config(page_title="Scooter Routing", layout="wide")
    st.title("Scooter Redistribution")
    try:
        cases = json.loads((benchmark_dir / "manifest.json").read_text(encoding="utf-8-sig"))["cases"]
    except (OSError, ValueError, KeyError) as error:
        st.error(f"Cannot read benchmark manifest: {error}")
        return
    if not cases:
        st.error("The benchmark manifest contains no cases.")
        return

    options = {entry["id"]: entry for entry in sorted(cases, key=lambda entry: entry["id"])}
    default_case = "edge_closure_during_traversal" if project else "easy_daytime_s44"
    case_id = st.sidebar.selectbox("Scenario", list(options),
                                   index=list(options).index(default_case) if default_case in options else 0)
    case_path = benchmark_dir / options[case_id]["file"]
    try:
        scenario = load_case(case_path)
    except (OSError, ValueError) as error:
        st.error(f"Cannot load scenario: {error}")
        return

    st.caption(f"{scenario.difficulty.title()} · {scenario.period.title()} · {scenario.deadline_minutes:g} min deadline")
    mode = "Official Greedy replay"
    if project:
        mode = st.sidebar.radio("Run mode", ("Project simulation", mode))
    else:
        st.sidebar.info(import_error)

    events = None
    if mode == "Project simulation" and scenario.deadline_minutes > 0 and scenario.graph.edges:
        if st.sidebar.checkbox("Inject a road closure"):
            default_event = scenario.events[0] if scenario.events else None
            edge_ids = st.sidebar.multiselect("Roads to close", sorted(scenario.graph.edges),
                                              default=list(default_event.edge_ids) if default_event else [])
            at = st.sidebar.number_input("Closure minute", min_value=0.0, max_value=nextafter(scenario.deadline_minutes, 0.0),
                                         value=default_event.at_minute if default_event else scenario.deadline_minutes / 2)
            events = (ClosureEvent(at, tuple(edge_ids)),) if edge_ids else None
            if events:
                st.sidebar.caption("The injected closure replaces the case's scheduled closures for this run.")

    try:
        if mode == "Project simulation":
            plan, result = project(scenario, events)
            run = project_view(scenario, plan, result)
        else:
            solution = benchmark_dir / "results" / "solutions" / f"{case_id}.greedy.json"
            payload = json.loads(solution.read_text(encoding="utf-8-sig"))
            run = baseline_view(scenario, payload, run_evaluation(benchmark_dir, case_path, solution))
    except (OSError, ValueError, TypeError, KeyError) as error:
        st.error(f"Run failed: {error}")
        return

    st.subheader(run.method)
    for column, (label, value) in zip(st.columns(4), (
        ("Distance", f"{run.distance_km:.2f} km"),
        ("Makespan", f"{run.makespan_minutes:.2f} min"),
        ("Unmet target", run.unmet_target),
        ("Reroutes", run.reroute_count),
    ), strict=True):
        column.metric(label, value)

    _show_playback(scenario, run, events)

    route_tab, allocation_tab, inventory_tab, event_tab = st.tabs(
        ("Route sheets", "Allocation", "Inventory", "Events")
    )
    with route_tab:
        st.dataframe(run.visits, hide_index=True)
        st.dataframe(run.traversals, hide_index=True)
    with allocation_tab:
        st.dataframe(run.plan, hide_index=True)
    with inventory_tab:
        stations = sorted(scenario.stations.values(), key=lambda station: station.id)
        st.dataframe([{"Station": s.id, "Initial": s.available, "Target": s.target,
                       "Final": run.final_stock.get(s.id)} for s in stations], hide_index=True)
        trucks = sorted(scenario.trucks.values(), key=lambda truck: truck.id)
        st.dataframe([{"Truck": t.id, "Start node": t.start_node_id, "Capacity": t.capacity,
                       "Initial load": t.initial_load} for t in trucks], hide_index=True)
    with event_tab:
        st.dataframe(run.events, hide_index=True)
    for line in run.diagnostics:
        st.warning(line)

    if summary_path.is_file():
        with st.expander("Manifest benchmark summary"):
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            methods = summary["methods"]
            st.dataframe([
                {
                    "Method": name, "Cases": row["cases"], "Complete": row["complete"],
                    "Incomplete": row["incomplete"], "Errors": row["errors"],
                    "Unmet target": row["unmet_target"], "Recorded reroutes": row.get("reroutes_recorded"),
                    "Mean km": row.get("mean_complete_distance_km"),
                    "Mean min": row.get("mean_complete_makespan_minutes"),
                }
                for name, row in methods.items()
            ], hide_index=True)
            paired = summary["matched_complete"]
            if paired["cases"]:
                st.caption(f"{paired['cases']} cases completed by both methods")
                st.dataframe([
                    {
                        "Metric": label,
                        "Project mean": paired[key]["project_mean"],
                        "Baseline mean": paired[key]["baseline_mean"],
                        "Project − baseline": paired[key]["mean_delta_project_minus_baseline"],
                    }
                    for key, label in (("distance_km", "Distance (km)"),
                                       ("makespan_minutes", "Makespan (min)"))
                ], hide_index=True)
