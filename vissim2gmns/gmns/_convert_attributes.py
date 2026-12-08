"""Map optional INPX records to their GMNS fields and tables."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from json import dumps
from math import isfinite

import pandas as pd
from shapely.geometry import Point, Polygon

from vissim2gmns.func_lib.cvt_inpx import _inpx_records


LOCATION_COLUMNS = (
    "loc_id link_id ref_node_id lr x_coord y_coord z_coord loc_type zone_id gtfs_stop_id "
    "lane_num det_type detector_length_m vissim_detector_name vissim_lane_num "
    "vissim_controller_id vissim_port_no"
).split()
ZONE_COLUMNS = "zone_id name boundary super_zone".split()
LOCATION_OBJECTS = {
    "stop_sign": ("stopSigns", "stopSign"),
    "priority_rule": ("priorityRules", "priorityRule"),
    "parking": ("parkingLots", "parkingLot"),
    "public_transport_stop": ("ptStops", "ptStop"),
    "data_collection_point": ("dataCollectionPoints", "dataCollectionPoint"),
    "desired_speed_decision": ("desSpeedDecisions", "desSpeedDecision"),
    "reduced_speed_area": ("reducedSpeedAreas", "reducedSpeedArea"),
}
LINK_NUMERIC_FIELDS = {
    "grade": (-100, 100),
    "capacity": (0, float("inf")),
    "free_speed": (0, 200),
    "toll": (0, float("inf")),
    "row_width": (0, float("inf")),
}
LINK_CATEGORIES = {
    "bike_facility": {
        "unseparated bike lane",
        "buffered bike lane",
        "separated bike lane",
        "counter-flow bike lane",
        "paved shoulder",
        "shared lane",
        "shared use path",
        "off-road unpaved trail",
        "other",
        "none",
    },
    "ped_facility": {
        "unknown",
        "none",
        "shoulder",
        "sidewalk",
        "offstreet_path",
        "crosswalk",
    },
    "parking": {"unknown", "none", "parallel", "angle", "other"},
}


def _number(
    value: object,
    *,
    scale: int = 1,
    minimum: float = 0,
    maximum: float = float("inf"),
) -> float | None:
    try:
        number = float(value) / scale
    except (TypeError, ValueError, OverflowError):
        return None
    if isfinite(number) and minimum <= number <= maximum:
        return number
    return None


def _integer(value: object, *, maximum: float = float("inf")) -> int | None:
    number = _number(value, maximum=maximum)
    return int(number) if number is not None and number.is_integer() else None


def source_fields(record: dict, columns: Collection[str]) -> dict:
    """Encode XML fields without overwriting standard or derived columns."""
    fields = {}
    for name, value in record.items():
        column = f"inpx_{name}" if name in columns or name.startswith("inpx_") else name
        fields[column] = (
            dumps(value, ensure_ascii=False)
            if isinstance(value, (dict, list))
            else value
        )
    return fields


def standard_table(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    table = pd.DataFrame(rows)
    extra_columns = table.columns.difference(columns, sort=False)
    return table.reindex(columns=[*columns, *extra_columns])


def _field_name(name: str) -> str:
    return name.casefold().replace("_", "").replace(" ", "")


def uda_names(network: dict, object_type: str) -> dict[str, tuple[str, ...]]:
    """Identify scalar INPX user-defined attributes by their declared name."""
    definitions = _inpx_records(
        network.get("userDefinedAttributes"), "userDefinedAttribute"
    )
    return {
        definition["@no"]: tuple(
            definition[key]
            for key in ("@nameShort", "@nameLong")
            if definition.get(key)
        )
        for definition in definitions
        if definition.get("@objType", "").upper() == object_type
        and definition.get("@dataSrcType", "DATA") == "DATA"
        and not definition.get("@subAttrs")
        and definition.get("@no")
    }


def named_fields(
    record: dict, definitions: dict[str, tuple[str, ...]]
) -> dict[str, str]:
    """Resolve explicitly named attributes and stored user-defined values."""
    fields = {
        _field_name(name): entry["@value"]
        for entry in _inpx_records(record, "uda")
        if entry.get("@key") in definitions and "@value" in entry
        for name in definitions[entry["@key"]]
    }
    fields.update(
        (_field_name(name[1:]), value)
        for name, value in record.items()
        if name.startswith("@")
    )
    return fields


def link_fields(record: dict, definitions: dict[str, tuple[str, ...]]) -> dict:
    fields = named_fields(record, definitions)
    row = {}
    for name, (minimum, maximum) in LINK_NUMERIC_FIELDS.items():
        value = _number(fields.get(_field_name(name)), minimum=minimum, maximum=maximum)
        if value is not None:
            row[name] = value
    for name in ("facility_type", "jurisdiction"):
        if value := fields.get(_field_name(name), "").strip():
            row[name] = value
    for name, choices in LINK_CATEGORIES.items():
        value = fields.get(_field_name(name), "").strip().lower()
        if value in choices:
            row[name] = value

    if "grade" not in row:
        row["grade"] = _number(record.get("@gradient"), minimum=-100, maximum=100)
    if "free_speed" not in row and record.get("@mesoSpeedModel") == "LINKBASED":
        row["free_speed"] = _number(record.get("@mesoSpeed"), maximum=200)
    return row


def lane_fields(record: dict) -> dict:
    barriers = {}
    fields = named_fields(record, {})
    for side, attribute in (("l", "noLnChL"), ("r", "noLnChR")):
        barrier = fields.get(f"{side}barrier")
        if barrier in {"none", "regulatory", "physical"}:
            barriers[f"{side}_barrier"] = barrier
            continue
        restrictions = record.get(attribute)
        all_vehicle_types = (
            isinstance(restrictions, dict)
            and restrictions.get("@allVehTypes") == "true"
        )
        if all_vehicle_types or record.get(f"@{attribute}AllVehTypes") == "true":
            barriers[f"{side}_barrier"] = "regulatory"
    return barriers


def vehicle_types_and_classes(network: dict) -> tuple[set[str], dict[str, set[str]]]:
    types = {
        record["@no"]
        for record in _inpx_records(network.get("vehicleTypes"), "vehicleType")
        if record.get("@no")
    }
    classes = {}
    for record in _inpx_records(network.get("vehicleClasses"), "vehicleClass"):
        if number := record.get("@no"):
            members = record.get("vehTypes")
            references = _inpx_records(members, "intObjectRef") + _inpx_records(
                members, "objectRef"
            )
            classes[number] = {ref["@key"] for ref in references if ref.get("@key")}
    return types, classes


@dataclass(frozen=True)
class LocatedObject:
    kind: str
    link_id: str
    station_m: float
    lane_num: int | None
    record: dict


def read_locations(
    network: dict,
    lengths: dict[str, float],
    lane_counts: dict[str, int],
    pedestrian_links: set[str],
    tolerance_m: float,
) -> list[LocatedObject]:
    """Read point objects in original Vissim link and station coordinates."""
    objects = []
    for kind, (group, tag) in LOCATION_OBJECTS.items():
        for record in _inpx_records(network.get(group), tag):
            objects.append((kind, record, record))
    for record in _inpx_records(
        network.get("vehicleTravelTimeMeasurements"), "vehicleTravelTimeMeasurement"
    ):
        for endpoint in ("start", "end"):
            if isinstance(point := record.get(endpoint), dict):
                objects.append((f"travel_time_{endpoint}", record, point))

    locations = []
    for kind, record, point in objects:
        lane_num = None
        if lane_reference := point.get("@lane"):
            parts = lane_reference.split()
            if len(parts) != 2:
                continue
            link_id, lane = parts
            lane_count = lane_counts.get(link_id, 0)
            source_lane = _integer(lane, maximum=lane_count)
            if not source_lane:
                continue
            if link_id not in pedestrian_links:
                lane_num = lane_count + 1 - source_lane
        else:
            link_id = point.get("@link")

        length = lengths.get(link_id)
        if length is None or not record.get("@no"):
            continue
        station = _number(point.get("@pos"), maximum=length + tolerance_m)
        if station is not None:
            locations.append(
                LocatedObject(kind, link_id, min(station, length), lane_num, record)
            )
    return locations


def section_start_at(cuts: list[float], station_m: float) -> float:
    """Use the downstream section at a cut and the last section at link end."""
    return cuts[min(bisect_right(cuts, station_m) - 1, len(cuts) - 2)]


def location_control(
    location: LocatedObject, controllers: dict[str, dict]
) -> str | None:
    if location.lane_num is None or location.kind not in {"stop_sign", "priority_rule"}:
        return None
    record = location.record
    signal = record.get("@sg", "").split()
    has_signal = bool(signal and signal[0] != "0")
    if location.kind == "stop_sign":
        if not has_signal:
            return "stop"
        if len(signal) == 2 and _integer(signal[1]) and signal[0] in controllers:
            if controllers[signal[0]].get("@active") != "false":
                return "signal_with_RTOR"
    if (
        location.kind == "priority_rule"
        and not has_signal
        and record.get("@allVehTypes") == "true"
        and record.get("@affectDrivDir", "FORWARD") == "FORWARD"
        and _inpx_records(record.get("conflictMarkers"), "conflictMarker")
    ):
        return "yield"
    return None


def apply_location_controls(
    controls: list[tuple[LocatedObject, float, str]],
    incoming: dict[tuple[str, float], str],
    tables: dict[str, pd.DataFrame],
    inc_fields: bool,
) -> None:
    if not controls:
        return
    by_lane = defaultdict(list)
    for location, station, control in controls:
        by_lane[incoming[location.link_id, station], location.lane_num].append(
            (control, location.record)
        )

    priority = {"yield": 1, "stop": 2, "signal": 3, "signal_with_RTOR": 4}
    movements = tables["movement"]
    nodes = tables["node"].set_index("node_id", drop=False)
    movements["ctrl_type"] = movements["ctrl_type"].astype("string")
    nodes["ctrl_type"] = nodes["ctrl_type"].astype("string")
    for movement in movements.itertuples():
        sources = by_lane.get((movement.ib_link_id, movement.start_ib_lane))
        if not sources:
            continue
        control = max((kind for kind, _ in sources), key=priority.__getitem__)
        if priority[control] > priority.get(movement.ctrl_type, 0):
            movements.at[movement.Index, "ctrl_type"] = control
        if priority[control] > priority.get(nodes.at[movement.node_id, "ctrl_type"], 0):
            nodes.at[movement.node_id, "ctrl_type"] = control
        if inc_fields:
            movements.at[movement.Index, "vissim_controls"] = dumps(
                [record for _, record in sources], ensure_ascii=False
            )
    tables["node"] = nodes.reset_index(drop=True)


def add_locations_and_zones(
    network: dict,
    locations: list[LocatedObject],
    cuts_by_link: dict[str, list[float]],
    outgoing: dict[tuple[str, float], str],
    tables: dict[str, pd.DataFrame],
    inc_fields: bool,
) -> None:
    zones = {}
    for record in _inpx_records(network.get("zones"), "zone"):
        if zone_id := record.get("@no"):
            zones[zone_id] = {"zone_id": zone_id, "name": record.get("@name")}
            if inc_fields:
                zones[zone_id].update(source_fields(record, ZONE_COLUMNS))

    if locations:
        links = tables["link"].set_index("link_id")
        rows = []
        for location in locations:
            record = location.record
            start = section_start_at(cuts_by_link[location.link_id], location.station_m)
            section = outgoing[location.link_id, start]
            row = {
                "loc_id": f"{location.kind}:{record['@no']}",
                "link_id": section,
                "ref_node_id": links.at[section, "from_node_id"],
                "lr": location.station_m - start,
                "loc_type": location.kind,
                "lane_num": location.lane_num,
            }
            if location.kind == "parking" and _integer(zone_id := record.get("@zone")):
                row["zone_id"] = zone_id
                zones.setdefault(zone_id, {"zone_id": zone_id})
            if inc_fields:
                row.update(source_fields(record, LOCATION_COLUMNS))
            rows.append(row)

        location_table = standard_table(rows, LOCATION_COLUMNS).astype(
            {"lane_num": "Int64", "vissim_lane_num": "Int64", "vissim_port_no": "Int64"}
        )
        if "location" in tables:
            location_table = pd.concat(
                [tables["location"], location_table], ignore_index=True
            )
        tables["location"] = location_table

    if zones:
        tables["zone"] = standard_table(list(zones.values()), ZONE_COLUMNS)


def add_node_metadata(
    network: dict,
    cuts_by_link: dict[str, list[float]],
    node_ids: dict[tuple[str, float], int],
    local_coordinates: dict[int, tuple[float, float]],
    tables: dict[str, pd.DataFrame],
    inc_fields: bool,
) -> None:
    """Associate Vissim evaluation nodes through their link segments or polygons."""
    matching_nodes = defaultdict(list)
    definitions = uda_names(network, "NODE")
    for record in _inpx_records(network.get("nodes"), "node"):
        candidates = set()
        for segment in _inpx_records(record.get("linkSegs"), "linkSegment"):
            link_id = segment.get("@link")
            if not (cuts := cuts_by_link.get(link_id)):
                continue
            start = _number(segment.get("@fromPos"), maximum=cuts[-1])
            end = _number(
                segment.get("@internalToPos", -1), minimum=-1, maximum=cuts[-1]
            )
            if end == -1:
                end = cuts[-1]
            if start is not None and end is not None:
                for station in cuts[bisect_left(cuts, start) : bisect_right(cuts, end)]:
                    candidates.add(node_ids[link_id, station])
        if not candidates:
            geometry = record.get("geometry") or {}
            points = _inpx_records(geometry.get("points"), "point")
            coordinates = [
                (
                    _number(point.get("@x"), minimum=-float("inf")),
                    _number(point.get("@y"), minimum=-float("inf")),
                )
                for point in points
            ]
            if len(coordinates) >= 3 and all(
                None not in point for point in coordinates
            ):
                polygon = Polygon(coordinates)
                if polygon.is_valid:
                    west, south, east, north = polygon.bounds
                    candidates = {
                        node_id
                        for node_id, (x, y) in local_coordinates.items()
                        if west <= x <= east
                        and south <= y <= north
                        and polygon.covers(Point(x, y))
                    }
        for node_id in candidates:
            matching_nodes[node_id].append((record, len(candidates) == 1))

    if not matching_nodes:
        return
    nodes = (
        tables["node"]
        .set_index("node_id", drop=False)
        .astype({"name": "string", "zone_id": "string", "node_type": "string"})
    )
    zone_ids = set(tables["zone"]["zone_id"]) if "zone" in tables else set()
    for node_id, matches in matching_nodes.items():
        if len(matches) == 1 and matches[0][1]:
            record = matches[0][0]
            fields = named_fields(record, definitions)
            if name := record.get("@name"):
                nodes.at[node_id, "name"] = name
            if node_type := fields.get("nodetype"):
                nodes.at[node_id, "node_type"] = node_type
            if (
                zone_id := fields.get("zoneid") or record.get("@anmZoneNo")
            ) in zone_ids:
                nodes.at[node_id, "zone_id"] = zone_id
        if inc_fields:
            nodes.at[node_id, "vissim_nodes"] = dumps(
                [record for record, _ in matches], ensure_ascii=False
            )
    tables["node"] = nodes.reset_index(drop=True)
