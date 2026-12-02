"""Preserve source lane geometry for a simple four-arm Vissim intersection."""

from collections import defaultdict
from collections.abc import Iterable
from math import dist
from pathlib import Path
from xml.etree import ElementTree as ET

from shapely.geometry import LineString
from shapely.ops import substring


def _shape(points: Iterable[tuple[float, ...]]) -> str:
    return " ".join(",".join(f"{axis:.6f}" for axis in point) for point in points)


def write_single_junction_inputs(
    inpx: ET.Element, imported_network: Path
) -> tuple[Path, Path, Path] | None:
    """Write plain SUMO inputs when continuous links meet at one junction.

    Each of the four single-lane Vissim links spans the intersection. Incoming
    and outgoing stations are derived from the Vissim connectors and stop lines.
    SUMO builds its junction and right-of-way logic from these explicit movements.
    """
    links = inpx.findall("./links/link")
    if len(links) != 12:
        return None
    roads = [link for link in links if link.find("fromLinkEndPt") is None]
    if len(roads) != 4 or any(len(link.findall("./lanes/lane")) != 1 for link in links):
        return None

    centerlines = {}
    widths = {}
    turns = {}
    departures = defaultdict(list)
    arrivals = defaultdict(list)
    try:
        for link in links:
            points = link.findall("./geometry/linkPolyPts/*")
            if len(points) < 2 or any(
                float(point.get("zOffset", "0")) for point in points
            ):
                return None
            centerlines[link.attrib["no"]] = LineString(
                [
                    (float(point.attrib["x"]), float(point.attrib["y"]))
                    for point in points
                ]
            )
        for road in roads:
            widths[road.attrib["no"]] = float(road.find("./lanes/lane").attrib["width"])
        for link in links:
            if link.attrib["no"] in widths:
                continue
            start = link.find("fromLinkEndPt")
            end = link.find("toLinkEndPt")
            if start is None or end is None:
                return None
            from_link, from_lane = start.attrib["lane"].split()
            to_link, to_lane = end.attrib["lane"].split()
            if from_lane != "1" or to_lane != "1" or from_link == to_link:
                return None
            if from_link not in widths or to_link not in widths:
                return None
            from_pos, to_pos = float(start.attrib["pos"]), float(end.attrib["pos"])
            turns[link.attrib["no"]] = (from_link, to_link, from_pos, to_pos)
            departures[from_link].append(from_pos)
            arrivals[to_link].append(to_pos)
    except (KeyError, ValueError):
        return None

    if len({(start, end) for start, end, _, _ in turns.values()}) != 8:
        return None

    stop_at = {}
    exit_at = {}
    for link_id, width in widths.items():
        starts, ends = departures[link_id], arrivals[link_id]
        if len(starts) != 2 or len(ends) != 2 or width <= 0:
            return None
        # Both turns must leave and join within one lane width of their pair.
        if max(starts) - min(starts) > width or max(ends) - min(ends) > width:
            return None
        if (
            not 0
            < min(starts)
            <= max(starts)
            < min(ends)
            <= max(ends)
            < centerlines[link_id].length
        ):
            return None
        stop_at[link_id], exit_at[link_id] = min(starts), max(ends)

    for head in inpx.findall("./signalHeads/signalHead"):
        lane = head.get("lane", "").split()
        if len(lane) != 2 or lane[0] not in widths or lane[1] != "1":
            continue
        link_id = lane[0]
        try:
            position = float(head.attrib["pos"])
        except (KeyError, ValueError):
            continue
        if (
            0 < position <= stop_at[link_id]
            and min(departures[link_id]) - position <= widths[link_id]
        ):
            stop_at[link_id] = position

    through = {
        link_id: substring(centerlines[link_id], stop_at[link_id], exit_at[link_id])
        for link_id in widths
    }
    # Each direction crosses both perpendicular directions inside the junction.
    if any(
        sum(line.crosses(other) for other in through.values()) != 2
        for line in through.values()
    ):
        return None

    raw = ET.parse(imported_network).getroot()
    raw_edges = [edge for edge in raw.findall("edge") if not edge.get("function")]
    incoming = {edge.get("from"): edge for edge in raw_edges}
    outgoing = {edge.get("to"): edge for edge in raw_edges}
    if any(
        f"{link_id}-begin" not in incoming or f"{link_id}-end" not in outgoing
        for link_id in widths
    ):
        return None

    nodes, edges, connections = (
        ET.Element("nodes"),
        ET.Element("edges"),
        ET.Element("connections"),
    )
    junction_id = "0"
    gates = [
        point
        for line in through.values()
        for point in (line.coords[0], line.coords[-1])
    ]
    center_x, center_y = (sum(axis) / len(axis) for axis in zip(*gates))
    ET.SubElement(
        nodes, "node", id=junction_id, x=str(center_x), y=str(center_y), type="priority"
    )

    for link_id, width in widths.items():
        centerline = centerlines[link_id]
        begin, end = f"{link_id}-begin", f"{link_id}-end"
        for node_id, (x, y) in (
            (begin, centerline.coords[0]),
            (end, centerline.coords[-1]),
        ):
            ET.SubElement(nodes, "node", id=node_id, x=str(x), y=str(y))

        sections = (
            (
                begin,
                junction_id,
                incoming[begin],
                substring(centerline, 0, stop_at[link_id]),
            ),
            (
                junction_id,
                end,
                outgoing[end],
                substring(centerline, exit_at[link_id], centerline.length),
            ),
        )
        for index, (start, finish, native_edge, section) in enumerate(sections):
            native_lane = native_edge.find("lane")
            if native_lane is None:
                return None
            lane_attributes = {
                key: native_lane.attrib[key]
                for key in ("speed", "allow", "disallow")
                if key in native_lane.attrib
            }
            edge_attributes = {
                key: native_edge.attrib[key]
                for key in ("name", "priority")
                if key in native_edge.attrib
            }
            shape = _shape(section.coords)
            edge = ET.SubElement(
                edges,
                "edge",
                id=f"{link_id}[{index}]",
                attrib={"from": start, "to": finish},
                numLanes="1",
                width=str(width),
                spreadType="center",
                shape=shape,
                **edge_attributes,
            )
            ET.SubElement(edge, "lane", index="0", shape=shape, **lane_attributes)

    movements = {
        link_id: (link_id, link_id, list(line.coords))
        for link_id, line in through.items()
    }
    for turn_id, (from_link, to_link, from_pos, to_pos) in turns.items():
        entry = substring(centerlines[from_link], stop_at[from_link], from_pos)
        exit_section = substring(centerlines[to_link], to_pos, exit_at[to_link])
        turn_points = list(centerlines[turn_id].coords)
        if (
            dist(entry.coords[-1], turn_points[0]) > widths[from_link] / 2
            or dist(exit_section.coords[0], turn_points[-1]) > widths[to_link] / 2
        ):
            return None
        points = [*entry.coords, *turn_points[1:-1], *exit_section.coords]
        movements[turn_id] = (from_link, to_link, points)

    movement_ids = {}
    for link_id, (start, finish, points) in movements.items():
        from_edge, to_edge = f"{start}[0]", f"{finish}[1]"
        ET.SubElement(
            connections,
            "connection",
            attrib={"from": from_edge, "to": to_edge},
            fromLane="0",
            toLane="0",
            shape=_shape(points),
        )
        movement_ids[link_id] = f"{from_edge}->{to_edge}"

    prohibitions = set()
    for conflict in inpx.findall("./conflictAreas/conflictArea"):
        first = movement_ids.get(conflict.get("link1") or conflict.get("linkA"))
        second = movement_ids.get(conflict.get("link2") or conflict.get("linkB"))
        if first is None or second is None or first == second:
            continue
        status = conflict.get("status")
        if status in ("ONEYIELDSTWO", "BHASRIGHTOFWAY"):
            prohibitions.add((second, first))
        elif status in ("TWOYIELDSONE", "AHASRIGHTOFWAY"):
            prohibitions.add((first, second))
    for winner, loser in sorted(prohibitions):
        ET.SubElement(connections, "prohibition", prohibitor=winner, prohibited=loser)

    node_file = imported_network.with_name("junction.nod.xml")
    edge_file = imported_network.with_name("junction.edg.xml")
    connection_file = imported_network.with_name("junction.con.xml")
    for path, root in (
        (node_file, nodes),
        (edge_file, edges),
        (connection_file, connections),
    ):
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return node_file, edge_file, connection_file
