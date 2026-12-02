"""Build SUMO edges from Vissim link and connector geometry."""

import logging
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from xml.etree import ElementTree as ET

from shapely.geometry import LineString, Point
from shapely.ops import substring

from vissim2gmns.vissim2sumo._junction_geometry import _shape

logger = logging.getLogger(__name__)

# Vissim often attaches adjacent connectors a few millimetres apart.
PORT_SPACING_M = 0.05
MIN_EDGE_LENGTH_M = 0.1
DEFAULT_SPEED_MPS = "13.89"

Port = tuple[str, float]
Movement = tuple[str, str]


@dataclass(frozen=True)
class Attachment:
    port: Port
    lanes: tuple[tuple[int, ...], ...]


Connectors = dict[str, tuple[Attachment, Attachment]]


def has_connector_route_endpoints(inpx: ET.Element) -> bool:
    """Check whether static demand needs connectors as regular SUMO edges."""
    connector_ids = {
        link.attrib["no"] for link in inpx.findall("./links/link[fromLinkEndPt]")
    }
    return any(
        decision.get("link") in connector_ids
        or any(
            route.get("destLink") in connector_ids
            for route in decision.findall(".//vehicleRouteStatic")
        )
        for decision in inpx.findall(
            "./vehicleRoutingDecisionsStatic/vehicleRoutingDecisionStatic"
        )
    )


def native_topology_is_complete(inpx: ET.Element, network: Path) -> bool:
    """Check if netconvert kept every Vissim road and lane-to-lane movement."""
    net = ET.parse(network)
    road_ids = {}
    lane_counts = defaultdict(int)
    for edge in net.findall("edge"):
        if not edge.get("function"):
            edge_id = edge.attrib["id"]
            road_id = edge_id.split("[", 1)[0]
            road_ids[edge_id] = road_id
            lane_counts[road_id] = max(lane_counts[road_id], len(edge.findall("lane")))
    native_movements = Counter(
        (
            road_ids[start],
            road_ids[end],
            int(link.attrib["fromLane"]),
            int(link.attrib["toLane"]),
        )
        for link in net.findall("connection")
        if (start := link.get("from")) in road_ids
        and (end := link.get("to")) in road_ids
    )
    source_movements = Counter()
    for link in inpx.findall("./links/link"):
        start, end = link.find("fromLinkEndPt"), link.find("toLinkEndPt")
        if start is None and end is None:
            road_id = link.attrib["no"]
            if road_id not in lane_counts or lane_counts[road_id] < len(
                link.findall("./lanes/lane")
            ):
                return False
        elif start is not None and end is not None:
            from_road, from_lane = start.attrib["lane"].split()
            to_road, to_lane = end.attrib["lane"].split()
            if from_road == to_road:
                return False
            source_movements.update(
                (from_road, to_road, int(from_lane) + lane - 1, int(to_lane) + lane - 1)
                for lane, _ in enumerate(link.findall("./lanes/lane"))
            )
        else:
            return False
    return not (source_movements - native_movements)


def validate_link_topology(
    network: Path, edge_file: Path, connections_file: Path
) -> None:
    """Fail conversion if netconvert alters the requested lane connections."""

    def movements(tree: ET.ElementTree) -> set[tuple[str, str, str, str]]:
        return {
            (
                connection.attrib["from"],
                connection.attrib["to"],
                connection.attrib["fromLane"],
                connection.attrib["toLane"],
            )
            for connection in tree.findall("connection")
            if not connection.attrib["from"].startswith(":") and connection.get("to")
        }

    net = ET.parse(network)
    actual_edges = {
        edge.attrib["id"] for edge in net.findall("edge") if not edge.get("function")
    }
    expected_edges = {edge.attrib["id"] for edge in ET.parse(edge_file).findall("edge")}
    if actual_edges != expected_edges:
        example = min(expected_edges ^ actual_edges)
        raise RuntimeError(
            f"SUMO changed the Vissim edge set. Affected edge: {example}."
        )
    expected = movements(ET.parse(connections_file))
    actual = movements(net)
    missing, extra = expected - actual, actual - expected
    if missing or extra:
        example = min(missing or extra)
        raise RuntimeError(
            f"SUMO changed the Vissim topology: {len(missing)} missing and {len(extra)} "
            f"unexpected lane connections. Affected movement: {example}."
        )


def _attachment(
    endpoint: ET.Element,
    connector_lanes: list[ET.Element],
    shapes: dict[str, LineString],
    *,
    departure: bool,
) -> Attachment:
    if "link" in endpoint.attrib:
        link_id = endpoint.attrib["link"]
        reference_tag = "fromLanes" if departure else "toLanes"
        lane_indices = []
        for lane in connector_lanes:
            indices = []
            for reference in lane.findall(f"./{reference_tag}/*"):
                road, index = reference.attrib["key"].split()
                if road != link_id:
                    raise ValueError(
                        f"Lane reference {reference.attrib['key']} is outside link {link_id}."
                    )
                indices.append(int(index) - 1)
            lane_indices.append(tuple(dict.fromkeys(indices)))
    else:
        link_id, lane = endpoint.attrib["lane"].split()
        lane_indices = [
            (int(lane) - 1 + index,) for index, _ in enumerate(connector_lanes)
        ]
    length = shapes[link_id].length
    station = float(endpoint.attrib["pos"])
    spacing = min(PORT_SPACING_M, length / 4)
    if not -PORT_SPACING_M <= station <= length + PORT_SPACING_M:
        raise ValueError(
            f"Connector station {station} is outside Vissim link {link_id}."
        )

    if station <= spacing:
        station = 0.0
    elif station >= length - spacing:
        station = length
    elif length > 2 * PORT_SPACING_M:
        station = round(station, 1)
    # Reserve a sliver of road between arrivals and departures at the same
    # station, including connectors that land at the very end of a link.
    if departure:
        station = min(length, station + spacing)
    else:
        station = max(0.0, station - spacing)
    return Attachment((link_id, round(station, 6)), tuple(lane_indices))


def _conflict_ports(
    source: ET.Element,
    shapes: dict[str, LineString],
    stations: dict[str, set[float]],
) -> tuple[list[tuple[str, str]], dict[Port, set[Port]]]:
    """Identify active priority pairs and shared nodes at unambiguous crossings."""
    groups: dict[Port, set[Port]] = {}
    priorities = []
    for area in source.findall("./conflictAreas/conflictArea"):
        status = area.get("status")
        first = area.get("linkA") or area.get("link1")
        second = area.get("linkB") or area.get("link2")
        if first not in shapes or second not in shapes or first == second:
            continue
        if status in ("AHASRIGHTOFWAY", "TWOYIELDSONE"):
            priorities.append((first, second))
        elif status in ("BHASRIGHTOFWAY", "ONEYIELDSTWO"):
            priorities.append((second, first))
        else:
            continue

        intersection = shapes[first].intersection(shapes[second])
        if not isinstance(intersection, Point) or intersection.is_empty:
            continue

        ports = []
        elevations = []
        for link_id in (first, second):
            position = shapes[link_id].project(intersection)
            point = shapes[link_id].interpolate(position)
            elevations.append(point.z if point.has_z else 0.0)
            if min(position, shapes[link_id].length - position) <= PORT_SPACING_M:
                break
            nearest = min(
                stations[link_id],
                key=lambda station: (abs(station - position), station),
            )
            if abs(nearest - position) <= PORT_SPACING_M:
                position = nearest
            ports.append((link_id, round(position, 6)))
        if len(ports) != 2 or abs(elevations[0] - elevations[1]) > 1.0:
            continue
        left, right = ports
        members = groups.get(left, {left}) | groups.get(right, {right})
        if len({link_id for link_id, _ in members}) != len(members):
            continue
        for port in members:
            groups[port] = members
            stations[port[0]].add(port[1])
    return priorities, groups


def _read_centerlines(
    inpx: ET.Element, links: dict[str, ET.Element], lanes: dict[str, list[ET.Element]]
) -> dict[str, LineString]:
    shapes: dict[str, LineString] = {}
    levels = {
        level.attrib["no"]: float(level.attrib["zCoord"])
        for level in inpx.findall("./levels/level")
    }
    for link_id, link in links.items():
        points = link.findall("./geometry/linkPolyPts/*")
        if len(points) < 2 or not lanes[link_id]:
            raise ValueError(
                f"Vissim link {link_id} needs at least two points and one lane."
            )
        elevation = levels.get(link.get("level"), 0.0)
        coordinates = [
            (
                float(point.attrib["x"]),
                float(point.attrib["y"]),
                elevation + float(point.get("zOffset", "0")),
            )
            for point in points
        ]
        if any(not isfinite(axis) for point in coordinates for axis in point):
            raise ValueError(f"Vissim link {link_id} has non-finite coordinates.")
        shape = LineString(coordinates)
        if round(shape.length, 6) <= 0:
            raise ValueError(f"Vissim link {link_id} has no horizontal length.")
        shapes[link_id] = shape
    return shapes


def _read_connectors(
    links: dict[str, ET.Element],
    shapes: dict[str, LineString],
    lanes: dict[str, list[ET.Element]],
) -> Connectors:
    connectors = {}
    for link_id, link in links.items():
        start, end = link.find("fromLinkEndPt"), link.find("toLinkEndPt")
        if start is None and end is None:
            continue
        if start is None or end is None:
            raise ValueError(f"Vissim connector {link_id} is missing an attachment.")
        try:
            attachments = (
                _attachment(start, lanes[link_id], shapes, departure=True),
                _attachment(end, lanes[link_id], shapes, departure=False),
            )
        except KeyError as error:
            raise ValueError(
                f"Vissim connector {link_id} references an unknown link."
            ) from error

        for attachment in attachments:
            road_id, _ = attachment.port
            if not any(attachment.lanes) or any(
                not 0 <= index < len(lanes[road_id])
                for indices in attachment.lanes
                for index in indices
            ):
                raise ValueError(
                    f"Vissim connector {link_id} has invalid lanes on link {road_id}."
                )
        connectors[link_id] = attachments
    return connectors


def _split_stations(
    inpx: ET.Element, shapes: dict[str, LineString], connectors: Connectors
) -> dict[str, set[float]]:
    stations = {
        link_id: {0.0, round(shape.length, 6)} for link_id, shape in shapes.items()
    }
    for attachments in connectors.values():
        for attachment in attachments:
            road_id, station = attachment.port
            stations[road_id].add(station)

    for head in inpx.findall("./signalHeads/signalHead"):
        link_id, _ = head.attrib["lane"].split()
        if link_id in stations:
            length = shapes[link_id].length
            station = min(
                max(min(PORT_SPACING_M, length / 4), float(head.attrib["pos"])), length
            )
            stations[link_id].add(round(station, 6))

    # Routing boundaries give SUMO regular edges at the original start/end
    # positions, even when a routing decision or destination is on a connector.
    for decision in inpx.findall(
        "./vehicleRoutingDecisionsStatic/vehicleRoutingDecisionStatic"
    ):
        start_link = decision.get("link")
        endpoints = [
            (route.get("destLink"), route.get("destPos"), False)
            for route in decision.findall(".//vehicleRouteStatic")
        ]
        if start_link in connectors:
            endpoints.append((start_link, decision.get("pos"), True))
        for link_id, position, departure in endpoints:
            if link_id not in shapes or not position:
                continue
            position_m = float(position)
            length = shapes[link_id].length
            spacing = min(PORT_SPACING_M, length / 4)
            if departure:
                position_m = min(max(0.0, position_m), length - spacing)
            else:
                position_m = min(max(spacing, position_m), length)
            stations[link_id].add(round(position_m, 6))
    return stations


def _build_nodes(
    shapes: dict[str, LineString],
    sorted_stations: dict[str, list[float]],
    connectors: Connectors,
    crossing_groups: dict[Port, set[Port]],
) -> tuple[ET.Element, dict[Port, str]]:
    nodes_xml = ET.Element("nodes")
    node_ids = {}

    def add_node(port: Port, node_id: str | None = None) -> None:
        link_id, station = port
        x, y, z = shapes[link_id].interpolate(station).coords[0]
        node_id = node_id or f"{link_id}.{station:.6f}"
        node_ids[port] = node_id
        ET.SubElement(
            nodes_xml,
            "node",
            id=node_id,
            x=str(x),
            y=str(y),
            z=str(z),
            type="priority",
            radius="0",
        )

    terminal_ports = {}
    for link_id, (start, end) in connectors.items():
        terminal_ports[link_id, 0.0] = start.port
        terminal_ports[link_id, sorted_stations[link_id][-1]] = end.port
    for link_id, cuts in sorted_stations.items():
        for station in cuts:
            port = (link_id, station)
            if port in terminal_ports:
                continue
            crossing = crossing_groups.get(port)
            canonical = min(crossing) if crossing else port
            if canonical not in node_ids:
                add_node(canonical)
            node_ids[port] = node_ids[canonical]

    for port, attachment in terminal_ports.items():
        visited = {port}
        while attachment not in node_ids:
            if attachment in visited:
                raise ValueError(
                    f"Vissim connector {port[0]} has a circular attachment."
                )
            visited.add(attachment)
            attachment = terminal_ports[attachment]
        node_ids[port] = node_ids[attachment]

    # A loop or a conflict at a terminal port can give both ends of a section
    # the same node. Preserve that section by splitting its geometry.
    for link_id, cuts in sorted_stations.items():
        extra_cuts = []
        for start, end in zip(cuts, cuts[1:]):
            if node_ids[link_id, start] != node_ids[link_id, end]:
                continue
            midpoint = (start + end) / 2
            extra_cuts.append(midpoint)
            add_node((link_id, midpoint), f"{link_id}.{start:.6f}-{end:.6f}")
        cuts.extend(extra_cuts)
        cuts.sort()

    return nodes_xml, node_ids


def _build_edges(
    links: dict[str, ET.Element],
    lanes: dict[str, list[ET.Element]],
    shapes: dict[str, LineString],
    sorted_stations: dict[str, list[float]],
    connectors: Connectors,
    node_ids: dict[Port, str],
    native_lanes: dict[str, list[ET.Element]],
) -> tuple[ET.Element, dict[Port, str], dict[Port, str]]:
    edges_xml = ET.Element("edges")
    incoming = {}
    outgoing = {}

    for link_id, cuts in sorted_stations.items():
        lane_list = lanes[link_id]
        for index, (start, end) in enumerate(zip(cuts, cuts[1:])):
            from_node = node_ids[link_id, start]
            to_node = node_ids[link_id, end]
            edge_id = f"{link_id}[{index}]" if len(cuts) > 2 else link_id
            line = substring(shapes[link_id], start, min(end, shapes[link_id].length))
            edge = ET.SubElement(
                edges_xml,
                "edge",
                id=edge_id,
                attrib={"from": from_node, "to": to_node},
                shape=_shape(line.coords),
                length=f"{max(MIN_EDGE_LENGTH_M, end - start):.6f}",
                spreadType="center",
                numLanes=str(len(lane_list)),
                speed=DEFAULT_SPEED_MPS,
            )
            if name := links[link_id].get("name"):
                edge.set("name", name)
            for lane_index, lane in enumerate(lane_list):
                attributes = {}
                width = lane.get("width")
                if not width and link_id in connectors:
                    for attachment in connectors[link_id]:
                        if indices := attachment.lanes[lane_index]:
                            width = lanes[attachment.port[0]][indices[0]].get("width")
                            if width:
                                break
                if width and float(width) > 0:
                    attributes["width"] = width
                native = native_lanes.get(link_id, [])
                if lane_index < len(native):
                    attributes.update(
                        (key, native[lane_index].attrib[key])
                        for key in ("speed", "allow", "disallow")
                        if key in native[lane_index].attrib
                    )
                elif links[link_id].get("isPedArea") == "true":
                    attributes["allow"] = "pedestrian"
                for change, attribute in (
                    ("noLnChL", "changeLeft"),
                    ("noLnChR", "changeRight"),
                ):
                    if lane.find(f"{change}[@allVehTypes='true']") is not None:
                        attributes[attribute] = "ignoring"
                ET.SubElement(edge, "lane", index=str(lane_index), **attributes)
            ET.SubElement(edge, "param", key="vissim.startPos", value=str(start))
            ET.SubElement(edge, "param", key="vissim.endPos", value=str(end))
            outgoing[link_id, start] = edge_id
            incoming[link_id, end] = edge_id

    return edges_xml, incoming, outgoing


def _build_connections(
    lanes: dict[str, list[ET.Element]],
    sorted_stations: dict[str, list[float]],
    connectors: Connectors,
    node_ids: dict[Port, str],
    incoming: dict[Port, str],
    outgoing: dict[Port, str],
    priorities: list[tuple[str, str]],
) -> ET.Element:
    connections_xml = ET.Element("connections")
    connected_edges = set()
    movements_by_node: dict[str, dict[str, set[Movement]]] = defaultdict(
        lambda: defaultdict(set)
    )

    def connect(start_edge: str, end_edge: str, start_lane: int, end_lane: int) -> None:
        connected_edges.add(start_edge)
        ET.SubElement(
            connections_xml,
            "connection",
            attrib={"from": start_edge, "to": end_edge},
            fromLane=str(start_lane),
            toLane=str(end_lane),
        )

    for link_id, cuts in sorted_stations.items():
        for station in cuts[1:-1]:
            port = (link_id, station)
            start, end = incoming[port], outgoing[port]
            for lane_index in range(len(lanes[link_id])):
                connect(start, end, lane_index, lane_index)
            movements_by_node[node_ids[port]][link_id].add((start, end))

    for link_id, (start, end) in connectors.items():
        first = outgoing[link_id, 0.0]
        last = incoming[link_id, sorted_stations[link_id][-1]]
        predecessor = incoming[start.port]
        successor = outgoing[end.port]
        for lane_index, (incoming_lanes, outgoing_lanes) in enumerate(
            zip(start.lanes, end.lanes)
        ):
            for incoming_lane in incoming_lanes:
                connect(predecessor, first, incoming_lane, lane_index)
            for outgoing_lane in outgoing_lanes:
                connect(last, successor, lane_index, outgoing_lane)
        movements_by_node[node_ids[start.port]][link_id].add((predecessor, first))
        movements_by_node[node_ids[end.port]][link_id].add((last, successor))

    for edge_id in sorted(set(incoming.values()) - connected_edges):
        ET.SubElement(connections_xml, "connection", attrib={"from": edge_id})

    prohibitions = set()
    mapped_priorities = 0
    nodes_by_link = defaultdict(set)
    for node, movements in movements_by_node.items():
        for link_id in movements:
            nodes_by_link[link_id].add(node)
    for major, minor in priorities:
        matched = False
        for node in nodes_by_link[major] & nodes_by_link[minor]:
            movements = movements_by_node[node]
            for major_movement in movements[major]:
                for minor_movement in movements[minor]:
                    if major_movement[0] != minor_movement[0]:
                        prohibitions.add((major_movement, minor_movement))
                        matched = True
        mapped_priorities += matched
    for major, minor in sorted(prohibitions):
        ET.SubElement(
            connections_xml,
            "prohibition",
            prohibitor="->".join(major),
            prohibited="->".join(minor),
        )

    if mapped_priorities < len(priorities):
        logger.warning(
            "Mapped %d of %d active Vissim conflict areas to SUMO right-of-way rules. "
            "The remaining areas did not have a shared SUMO junction with separate approaches.",
            mapped_priorities,
            len(priorities),
        )

    return connections_xml


def write_link_topology_inputs(
    inpx: ET.Element, imported_network: Path
) -> tuple[Path, Path, Path]:
    """Write explicit edges and lane connections from Vissim source geometry."""
    links = {link.attrib["no"]: link for link in inpx.findall("./links/link")}
    if not links:
        raise ValueError("The INPX network contains no links.")
    lanes = {link_id: link.findall("./lanes/lane") for link_id, link in links.items()}
    shapes = _read_centerlines(inpx, links, lanes)
    connectors = _read_connectors(links, shapes, lanes)
    stations = _split_stations(inpx, shapes, connectors)
    priorities, crossings = _conflict_ports(inpx, shapes, stations)
    sorted_stations = {link_id: sorted(cuts) for link_id, cuts in stations.items()}

    native_lanes = {}
    if imported_network.is_file():
        for edge in ET.parse(imported_network).findall("edge"):
            if not edge.get("function"):
                native_lanes.setdefault(
                    edge.attrib["id"].split("[", 1)[0], edge.findall("lane")
                )
    nodes_xml, node_ids = _build_nodes(shapes, sorted_stations, connectors, crossings)
    edges_xml, incoming, outgoing = _build_edges(
        links, lanes, shapes, sorted_stations, connectors, node_ids, native_lanes
    )
    connections_xml = _build_connections(
        lanes, sorted_stations, connectors, node_ids, incoming, outgoing, priorities
    )
    paths = (
        imported_network.with_name("links.nod.xml"),
        imported_network.with_name("links.edg.xml"),
        imported_network.with_name("links.con.xml"),
    )
    for root, filename in zip((nodes_xml, edges_xml, connections_xml), paths):
        ET.ElementTree(root).write(filename, encoding="utf-8", xml_declaration=True)
    return paths
