"""Export speed controls that have a single link or segment speed."""

from bisect import bisect_right
from collections import defaultdict
from itertools import pairwise
from json import dumps

import pandas as pd

from vissim2gmns.func_lib.cvt_inpx import _inpx_records
from vissim2gmns.gmns._convert_attributes import (
    LocatedObject,
    _number,
    section_start_at,
    standard_table,
    vehicle_types_and_classes,
)


SEGMENT_COLUMNS = (
    "segment_id link_id ref_node_id start_lr end_lr grade capacity free_speed lanes "
    "l_lanes_added r_lanes_added bike_facility ped_facility parking allowed_uses toll "
    "jurisdiction row_width"
).split()
SPEED_ASSIGNMENTS = {
    "desired_speed_decision": ("vehClassDesSpeedDistr", "vehClassDesSpeedDistribution"),
    "reduced_speed_area": ("vehClassSpeedRed", "vehClassSpeedReduction"),
}


def _median_speed(distribution: dict) -> float | None:
    points = []
    for point in _inpx_records(
        distribution.get("speedDistrDatPts"), "speedDistributionDataPoint"
    ):
        speed = _number(point.get("@x"))
        probability = _number(point.get("@fx"), maximum=1)
        if speed is None or probability is None:
            return None
        points.append((speed, probability))
    if not points or points[-1][1] != 1:
        return None
    if any(x1 < x0 or p1 < p0 for (x0, p0), (x1, p1) in pairwise(points)):
        return None
    if points[0][1] >= 0.5:
        return _number(points[0][0], maximum=200)
    for (x0, p0), (x1, p1) in pairwise(points):
        if p0 < 0.5 <= p1:
            median = x0 + (x1 - x0) * (0.5 - p0) / (p1 - p0)
            return _number(median, maximum=200)
    return None


def _uniform_speed(
    locations: list[LocatedObject],
    lane_count: int,
    vehicle_types: set[str],
    classes: dict[str, set[str]],
    speeds: dict[str, float | None],
    duration: float,
) -> float | None:
    """Require the same full-simulation speed for every lane and vehicle type."""
    lanes = defaultdict(set)
    assigned_speeds = set()
    for location in locations:
        record = location.record
        start = _number(record.get("@timeFrom", 0))
        end = _number(record.get("@timeTo", duration))
        if start != 0 or end is None or end < duration:
            return None
        group, tag = SPEED_ASSIGNMENTS[location.kind]
        for assignment in _inpx_records(record.get(group), tag):
            members = classes.get(assignment.get("@vehClass"))
            speed = speeds.get(assignment.get("@desSpeedDistr"))
            if not members or not members <= vehicle_types or speed is None:
                return None
            lanes[location.lane_num].update(members)
            assigned_speeds.add(speed)
    if (
        len(assigned_speeds) == 1
        and len(lanes) == lane_count
        and all(members == vehicle_types for members in lanes.values())
    ):
        return next(iter(assigned_speeds))
    return None


def add_speed_fields(
    network: dict,
    locations: list[LocatedObject],
    cuts_by_link: dict[str, list[float]],
    lane_counts: dict[str, int],
    outgoing: dict[tuple[str, float], str],
    tables: dict[str, pd.DataFrame],
    inc_fields: bool,
) -> None:
    controls = defaultdict(lambda: defaultdict(list))
    for location in locations:
        if location.kind not in SPEED_ASSIGNMENTS or location.lane_num is None:
            continue
        end = None
        if location.kind == "reduced_speed_area":
            length = _number(location.record.get("@length"))
            if not length:
                continue
            end = min(location.station_m + length, cuts_by_link[location.link_id][-1])
            if end <= location.station_m:
                continue
        controls[location.link_id][location.station_m, end].append(location)
    if not controls:
        return

    types, classes = vehicle_types_and_classes(network)
    if not types or not classes:
        return
    speeds = {
        record["@no"]: _median_speed(record)
        for record in _inpx_records(
            network.get("desSpeedDistributions"), "desSpeedDistribution"
        )
        if record.get("@no")
    }
    if not speeds:
        return
    duration = _number((network.get("simulation") or {}).get("@simPeriod")) or 86400
    links = tables["link"].set_index("link_id", drop=False)
    segments = []
    for link_id, ranges in controls.items():
        cuts = cuts_by_link[link_id]
        points = set(cuts)
        points.update(
            position for bounds in ranges for position in bounds if position is not None
        )
        speeds_by_range = {
            bounds: _uniform_speed(
                records, lane_counts[link_id], types, classes, speeds, duration
            )
            for bounds, records in ranges.items()
        }
        if all(speed is None for speed in speeds_by_range.values()):
            continue
        decisions = sorted(start for start, end in ranges if end is None)
        areas = [(start, end) for start, end in ranges if end is not None]
        section_ends = dict(pairwise(cuts))
        for start, end in pairwise(sorted(points)):
            active = [
                bounds for bounds in areas if bounds[0] <= start and end <= bounds[1]
            ]
            if not active and (decision_index := bisect_right(decisions, start)):
                active = [(decisions[decision_index - 1], None)]
            values = {speeds_by_range[bounds] for bounds in active}
            if len(values) != 1 or None in values:
                continue
            speed = next(iter(values))
            section_start = section_start_at(cuts, start)
            section_id = outgoing[link_id, section_start]
            full_section = start == section_start and end == section_ends[section_start]
            source_ids = (
                dumps(
                    [
                        f"{obj.kind}:{obj.record['@no']}"
                        for bounds in active
                        for obj in ranges[bounds]
                    ]
                )
                if inc_fields
                else None
            )
            link_speed = links.at[section_id, "free_speed"]
            if full_section and pd.isna(link_speed):
                links.at[section_id, "free_speed"] = speed
                if inc_fields:
                    links.at[section_id, "vissim_speed_locations"] = source_ids
            elif pd.isna(link_speed) or speed != link_speed:
                segment = {
                    "segment_id": len(segments) + 1,
                    "link_id": section_id,
                    "ref_node_id": links.at[section_id, "from_node_id"],
                    "start_lr": start - section_start,
                    "end_lr": end - section_start,
                    "free_speed": speed,
                }
                if inc_fields:
                    segment["vissim_speed_locations"] = source_ids
                segments.append(segment)
    tables["link"] = links.reset_index(drop=True)
    if segments:
        tables["segment"] = standard_table(segments, SEGMENT_COLUMNS)
