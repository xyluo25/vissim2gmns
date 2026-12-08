##############################################################
# Created Date: Tuesday, December 8th 2026
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################

from contextlib import ExitStack
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

import pandas as pd
from shapely.geometry import LineString
from shapely.ops import linemerge, substring

from vissim2gmns.func_lib.cvt_inpx import (
    _inpx_records,
    _offset_lane_geometries,
    _read_inpx_network,
)
from vissim2gmns.func_lib.geocoding_vissim_coord import cvt_vissim_to_wgs1984
from vissim2gmns.gmns._convert_attributes import (
    _number,
    add_locations_and_zones,
    add_node_metadata,
    apply_location_controls,
    lane_fields,
    link_fields,
    location_control,
    read_locations,
    source_fields,
    uda_names,
)
from vissim2gmns.gmns._convert_signal import convert_signals, read_signal_heads
from vissim2gmns.gmns._convert_speed import add_speed_fields
from vissim2gmns.gmns._convert_uses import add_use_fields


STATION_TOLERANCE_M = 0.001
LOCAL_CRS = (
    'LOCAL_CS["Vissim local",LOCAL_DATUM["Vissim local",0],UNIT["metre",1],'
    'AXIS["x",EAST],AXIS["y",NORTH]]'
)
# Include optional headers so the CSVs can use the published table schemas.
TABLE_COLUMNS = {
    "node": "node_id name x_coord y_coord z_coord node_type ctrl_type zone_id parent_node_id".split(),
    "link": (
        "link_id name from_node_id to_node_id directed geometry_id geometry parent_link_id "
        "dir_flag length grade facility_type capacity free_speed lanes bike_facility "
        "ped_facility parking allowed_uses toll jurisdiction row_width vissim_link_id"
    ).split(),
    "lane": "lane_id link_id lane_num allowed_uses r_barrier l_barrier width".split(),
    "movement": (
        "mvmt_id node_id name ib_link_id start_ib_lane end_ib_lane ob_link_id start_ob_lane "
        "end_ob_lane type penalty capacity ctrl_type mvmt_code allowed_uses geometry"
    ).split(),
    "config": (
        "dataset_name short_length long_length speed crs geometry_field_format currency "
        "version_number id_type"
    ).split(),
}

Port = tuple[str, float]
MapReference = tuple[float, float, float, float]


@dataclass(frozen=True)
class _Attachment:
    port: Port
    lane_pairs: tuple[tuple[int, int], ...]


def _read_links(
    links: dict[str, dict],
    level_heights: dict[str, float],
) -> tuple[dict[str, LineString], dict[str, list[dict]], dict[str, LineString]]:
    shapes = {}
    lanes = {}
    profiles = {}
    for link_id, link in links.items():
        geometry = link.get("geometry") or {}
        if "linkPolyPts" in geometry:
            points = (geometry["linkPolyPts"] or {}).get("linkPolyPoint")
        else:
            points = (geometry.get("points3D") or {}).get("point3D")
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError(
                f"Vissim link {link_id} needs at least two geometry points."
            )
        try:
            coordinates = [(float(point["@x"]), float(point["@y"])) for point in points]
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                f"Vissim link {link_id} has an invalid geometry point."
            ) from error
        if any(not isfinite(axis) for point in coordinates for axis in point):
            raise ValueError(f"Vissim link {link_id} has non-finite coordinates.")
        shape = LineString(coordinates)
        if not 0 < shape.length < float("inf"):
            raise ValueError(f"Vissim link {link_id} needs a positive, finite length.")
        shapes[link_id] = shape

        level = level_heights.get(link.get("@level"))
        elevations = []
        for point in points:
            if "@z" in point:
                elevation = _number(point["@z"], minimum=-float("inf"))
            elif "@zOffset" in point:
                offset = _number(point["@zOffset"], minimum=-float("inf"))
                elevation = (level or 0) + offset if offset is not None else None
            else:
                elevation = level
            if elevation is None or not isfinite(elevation):
                break
            elevations.append(elevation)
        if len(elevations) == len(coordinates):
            profiles[link_id] = LineString(
                [
                    (x, y, elevation)
                    for (x, y), elevation in zip(coordinates, elevations)
                ]
            )

        lane_elements = (link.get("lanes") or {}).get("lane", [])
        if not isinstance(lane_elements, list):
            lane_elements = [lane_elements]
        if not lane_elements:
            raise ValueError(f"Vissim link {link_id} has no lanes.")
        if len(lane_elements) > 10 and link.get("@isPedArea") != "true":
            raise ValueError(
                f"Vissim link {link_id} has {len(lane_elements)} lanes. "
                "GMNS numbering from the left shoulder supports at most 10 lanes."
            )
        lanes[link_id] = [lane or {} for lane in lane_elements]
    return shapes, lanes, profiles


def _read_attachment(
    endpoint: dict,
    connector_lanes: list[dict],
    lengths: dict[str, float],
    lanes: dict[str, list[dict]],
    *,
    departure: bool,
) -> _Attachment:
    if "@link" in endpoint:
        link_id = endpoint["@link"]
        reference_key = "fromLanes" if departure else "toLanes"
        lane_pairs = []
        for connector_lane, lane in enumerate(connector_lanes, start=1):
            references = (lane.get(reference_key) or {}).get("objectRef", [])
            if not isinstance(references, list):
                references = [references]
            for reference in references:
                referenced_link, lane_number = reference["@key"].split()
                if referenced_link != link_id:
                    raise ValueError(
                        f"Lane reference {reference['@key']} is outside link {link_id}."
                    )
                lane_pairs.append((int(lane_number), connector_lane))
    else:
        link_id, first_lane = endpoint["@lane"].split()
        lane_pairs = [
            (int(first_lane) + index, index + 1)
            for index in range(len(connector_lanes))
        ]

    if link_id not in lengths:
        raise ValueError(f"Unknown link {link_id}.")
    lane_count = len(lanes[link_id])
    if not lane_pairs or any(not 1 <= number <= lane_count for number, _ in lane_pairs):
        raise ValueError(f"Invalid lane references on link {link_id}.")

    # Vissim counts from the right. GMNS counts from the left in the travel direction.
    gmns_pairs = tuple(
        (lane_count + 1 - number, len(connector_lanes) + 1 - connector_lane)
        for number, connector_lane in dict.fromkeys(lane_pairs)
    )
    if not departure:
        gmns_pairs = tuple(
            (connector_lane, number) for number, connector_lane in gmns_pairs
        )

    length_m = lengths[link_id]
    station_m = float(endpoint["@pos"])
    if not -STATION_TOLERANCE_M <= station_m <= length_m + STATION_TOLERANCE_M:
        raise ValueError(
            f"Station {station_m} m is outside link {link_id} ({length_m} m)."
        )

    # A departure at the origin or arrival at the end still needs a section on
    # its travel side of the node. Reserve up to one millimetre in those cases.
    margin = min(STATION_TOLERANCE_M, length_m / 4)
    if station_m <= margin:
        station_m = margin if departure else 0.0
    elif station_m >= length_m - margin:
        station_m = length_m if departure else length_m - margin

    return _Attachment((link_id, station_m), gmns_pairs)


def _read_connectors(
    links: dict[str, dict], lengths: dict[str, float], lanes: dict[str, list[dict]]
) -> dict[str, tuple[_Attachment, _Attachment]]:
    connectors = {}
    for link_id, link in links.items():
        if "fromLinkEndPt" not in link and "toLinkEndPt" not in link:
            continue
        if not link.get("fromLinkEndPt") or not link.get("toLinkEndPt"):
            raise ValueError(
                f"Vissim connector {link_id} needs both endpoint attachments."
            )
        try:
            start = _read_attachment(
                link["fromLinkEndPt"], lanes[link_id], lengths, lanes, departure=True
            )
            end = _read_attachment(
                link["toLinkEndPt"], lanes[link_id], lengths, lanes, departure=False
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid Vissim connector {link_id}: {error}") from error
        if any(
            links[connected_id].get("@isPedArea") == "true"
            for connected_id in (link_id, start.port[0], end.port[0])
        ):
            raise ValueError(
                f"Vissim connector {link_id} references a pedestrian area."
            )
        connectors[link_id] = (start, end)
    return connectors


def _root_port(port: Port, parents: dict[Port, Port]) -> Port:
    while port in parents:
        parent = parents[port]
        if parent in parents:
            parents[port] = parents[parent]
        port = parents[port]
    return port


def _map_reference(parameters: dict) -> MapReference | None:
    try:
        map_x, map_y, net_x, net_y = (
            float(parameters[point][axis])
            for point in ("refPointMap", "refPointNet")
            for axis in ("@x", "@y")
        )
        reference = (map_x, map_y, net_x, net_y)
        if not all(isfinite(value) for value in reference) or (map_x, map_y) == (
            net_x,
            net_y,
        ):
            return None
        longitude, latitude = cvt_vissim_to_wgs1984(net_x, net_y, *reference)
        if -180 <= longitude <= 180 and -90 < latitude < 90:
            return reference
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return None


def _append_inpx_fields(
    tables: dict[str, pd.DataFrame],
    links: dict[str, dict],
    lanes: dict[str, list[dict]],
    shapes: dict[str, LineString],
    reference: MapReference | None,
) -> None:
    """Attach each source link and lane's attributes to its GMNS sections."""
    link_columns = set(TABLE_COLUMNS["link"]) | {"num_lanes", "geom"}
    lane_columns = set(TABLE_COLUMNS["lane"]) | {"lane_index", "geom"}
    source_links = {}
    source_lanes = {}
    for link_id, link in links.items():
        lane_definitions = lanes[link_id]
        lane_count = len(lane_definitions)
        centerline = shapes[link_id]
        geometries = _offset_lane_geometries(
            centerline, [float(lane.get("@width", 3.0)) for lane in lane_definitions]
        )
        for lane_num, geometry in geometries.items():
            if geometry.is_empty:
                geometry = centerline
            if reference:
                geometry = LineString(
                    [
                        cvt_vissim_to_wgs1984(x, y, *reference)
                        for x, y in geometry.coords
                    ]
                )
            geometries[lane_num] = geometry

        link_geometry = (
            geometries[1] if lane_count == 1 else linemerge(list(geometries.values()))
        )
        source_links[link_id] = source_fields(link, link_columns)
        source_links[link_id].update(num_lanes=lane_count, geom=link_geometry.wkt)

        for lane_index, lane in enumerate(lane_definitions, start=1):
            lane_num = lane_count + 1 - lane_index
            attributes = source_fields(lane, lane_columns)
            attributes.update(lane_index=lane_index, geom=geometries[lane_num].wkt)
            source_lanes[link_id, lane_num] = attributes

    link_table = tables["link"]
    lane_table = tables["lane"]
    source_link_by_section = dict(
        zip(link_table["link_id"], link_table["vissim_link_id"])
    )
    link_metadata = pd.DataFrame(
        [source_links[link_id] for link_id in link_table["vissim_link_id"]]
    )
    source_lane_columns = dict.fromkeys(
        key for attributes in source_lanes.values() for key in attributes
    )
    lane_metadata = pd.DataFrame(
        [
            source_lanes[source_link_by_section[link_id], lane_num]
            for link_id, lane_num in zip(lane_table["link_id"], lane_table["lane_num"])
        ],
        columns=list(source_lane_columns),
    )
    tables["link"] = link_table.join(link_metadata)
    tables["lane"] = lane_table.join(lane_metadata)


def _write_tables(tables: dict[str, pd.DataFrame], destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with ExitStack() as rollback:
        for name, table in tables.items():
            path = destination / f"{name}.csv"
            with path.open("x", encoding="utf-8", newline="") as csv_file:
                rollback.callback(path.unlink, missing_ok=True)
                table.to_csv(csv_file, index=False)
        rollback.pop_all()


def vissim_gmns(
    filename_inpx: str | Path,
    output_dir: str | Path | None = None,
    inc_fields: bool = False,
) -> dict[str, pd.DataFrame]:
    """Generate GMNS network tables from a Vissim INPX network.

    Args:
        filename_inpx: Source INPX file.
        output_dir: CSV destination. Defaults to the ``gmns_output`` subfolder
            of the INPX file's directory. Pass an empty string for an in-memory
            export. The CSV filenames must be available in the destination.
        inc_fields: Append INPX attributes to the tables that have matching
            source objects. The link and lane tables also include unsplit
            source geometries. Nested attributes are serialized as JSON.

    Returns:
        DataFrames keyed by ``node``, ``link``, ``lane``, ``movement``, and
        ``config``, plus the optional tables listed below. Each key is the
        CSV filename stem. The configuration records the CRS and units.

    Notes:
        A numbered ``signalController`` creates all six signal tables, even
        when some have zero rows. Detector records can also create a
        header-only ``location.csv`` when every location is skipped.

        .. list-table:: INPX records that populate optional GMNS tables
           :header-rows: 1
           :widths: 28 72

           * - GMNS table
             - INPX records and conditions for rows
           * - ``signal_controller.csv``
             - Numbered ``signalControllers/signalController`` records,
               including inactive controllers.
           * - ``signal_timing_plan.csv``
             - Active ``signalController`` records supply plans from embedded
               Vissig data or referenced ``.sig`` or ``.prbc`` files. The
               controller's own INPX timing attributes supply the fallback.
           * - ``signal_timing_phase.csv``
             - Controller ``sgs/signalGroup`` or ``sGs/signalGroup`` records,
               phases from loaded plans, and groups referenced by valid heads.
           * - ``signal_phase_mvmt.csv``
             - ``signalHeads/signalHead`` with a valid controller group
               reference in ``@sg`` and a resolvable position. Road heads
               bind phases to movements, and pedestrian heads bind to links.
           * - ``signal_coordination.csv``
             - Timing plans with a valid offset from ``signalController``
               attributes or the loaded timing program.
           * - ``signal_detector.csv``
             - ``detectors/detector`` with a controller and port assignment
               (``@sc`` and ``@portNo``) that resolves to an exported phase.
               The detector needs a valid length (zero by default) and a
               downstream head for the same controller and lane.
           * - ``location.csv``
             - Resolvable ``detector``, ``stopSign``, ``priorityRule``,
               ``parkingLot``, ``ptStop``, ``dataCollectionPoint``,
               ``desSpeedDecision``, and ``reducedSpeedArea`` records, plus
               ``start`` and ``end`` positions on ``vehicleTravelTimeMeasurement``.
               Detector locations are available independently of signal plans.
           * - ``zone.csv``
             - Numbered ``zones/zone`` records and positive ``@zone`` values
               from parking lots that have a resolvable location.
           * - ``segment.csv``
             - ``desSpeedDecision`` and ``reducedSpeedArea`` records linked
               to ``desSpeedDistribution`` records. The same median speed
               must apply to every lane and defined vehicle type throughout
               the simulation. A segment row records a local speed override.
               Full-section values can populate ``link.free_speed``.
           * - ``use_definition.csv``
             - ``vehicleTypes/vehicleType`` records with a valid
               ``persons_per_vehicle`` and passenger-car equivalent (``pce``),
               including values stored as user-defined attributes.
           * - ``use_group.csv``
             - ``vehicleClasses/vehicleClass`` records with one or more member
               types in ``vehTypes``. Each member must have an exported use
               definition.

    Raises:
        FileNotFoundError: The source INPX file is missing.
        ValueError: The source network has no links or has invalid topology.
        FileExistsError: A destination CSV already exists.
    """
    source = Path(filename_inpx)
    if not source.is_file():
        raise FileNotFoundError(f"Vissim INPX file not found: {source}")
    inpx_data = _read_inpx_network(source)
    links = {
        link["@no"]: link
        for link in _inpx_records(inpx_data.get("links"), "link")
        if link.get("@no")
    }
    if not links:
        raise ValueError(f"No Vissim links found in {source}.")

    level_heights = {
        level["@no"]: height
        for level in _inpx_records(inpx_data.get("levels"), "level")
        if level.get("@no")
        and (
            height := _number(
                level.get("@zCoord", level.get("@height")), minimum=-float("inf")
            )
        )
        is not None
    }
    shapes, lanes, profiles = _read_links(links, level_heights)
    lengths = {link_id: shape.length for link_id, shape in shapes.items()}
    lane_counts = {link_id: len(lane_list) for link_id, lane_list in lanes.items()}
    pedestrian_links = {
        link_id for link_id, link in links.items() if link.get("@isPedArea") == "true"
    }
    connectors = _read_connectors(links, lengths, lanes)
    controllers, signal_heads = read_signal_heads(
        inpx_data, lengths, lane_counts, pedestrian_links, STATION_TOLERANCE_M
    )
    locations = read_locations(
        inpx_data, lengths, lane_counts, pedestrian_links, STATION_TOLERANCE_M
    )
    stations = {link_id: {0.0, length} for link_id, length in lengths.items()}
    parents: dict[Port, Port] = {}

    # An INPX attachment identifies the node shared by the connector and its
    # neighbor. Coincident coordinates alone do not imply a connection.
    for link_id, (start, end) in connectors.items():
        for endpoint, attachment in ((0.0, start), (lengths[link_id], end)):
            attached_link, station = attachment.port
            stations[attached_link].add(station)
            port_root = _root_port((link_id, endpoint), parents)
            attached_root = _root_port(attachment.port, parents)
            if port_root != attached_root:
                parents[port_root] = attached_root

    for head in signal_heads:
        if head.lane_num is not None:
            stations[head.link_id].add(head.station_m)

    controls = []
    for location in locations:
        if control := location_control(location, controllers):
            length = lengths[location.link_id]
            margin = min(STATION_TOLERANCE_M, length / 4)
            station = min(max(location.station_m, margin), length - margin)
            stations[location.link_id].add(station)
            controls.append((location, station, control))

    parameters = inpx_data.get("netPara") or {}
    reference = _map_reference(parameters)
    gradient_from_z = (
        parameters.get("@linkGradBas") == "ZCOORDINATES"
        or parameters.get("@useGradFromZCoord") == "true"
    )
    link_udas = uda_names(inpx_data, "LINK")
    cuts_by_link = {link_id: sorted(cuts) for link_id, cuts in stations.items()}
    node_ids: dict[Port, int] = {}
    node_coordinates: dict[int, tuple[float, float]] = {}
    local_coordinates: dict[int, tuple[float, float]] = {}
    node_rows = []
    for link_id, cuts in cuts_by_link.items():
        for station in cuts:
            port = (link_id, station)
            root = _root_port(port, parents)
            if root not in node_ids:
                root_link, root_station = root
                x, y = shapes[root_link].interpolate(root_station).coords[0]
                node_id = len(node_coordinates) + 1
                node_ids[root] = node_id
                local_coordinates[node_id] = (x, y)
                node_coordinates[node_id] = (
                    cvt_vissim_to_wgs1984(x, y, *reference) if reference else (x, y)
                )
                node_x, node_y = node_coordinates[node_id]
                row = {"node_id": node_id, "x_coord": node_x, "y_coord": node_y}
                if root_link in profiles:
                    row["z_coord"] = profiles[root_link].interpolate(root_station).z
                if inc_fields:
                    row.update(vissim_link_id=root_link, vissim_link_pos_m=root_station)
                node_rows.append(row)
            node_ids[port] = node_ids[root]

    link_rows, lane_rows, movement_rows = [], [], []
    incoming: dict[Port, str] = {}
    outgoing: dict[Port, str] = {}
    for link_id, cuts in cuts_by_link.items():
        lane_count = lane_counts[link_id]
        is_pedestrian_area = link_id in pedestrian_links
        source_link_fields = link_fields(links[link_id], link_udas)
        try:
            widths = [
                float(lane["@width"]) if "@width" in lane else None
                for lane in reversed(lanes[link_id])
            ]
            if any(
                width is not None and (not isfinite(width) or width < 0)
                for width in widths
            ):
                raise ValueError("Lane widths must be finite and non-negative.")
        except (TypeError, ValueError) as error:
            raise ValueError(
                f"Vissim link {link_id} has an invalid lane width."
            ) from error

        for index, (start_m, end_m) in enumerate(zip(cuts, cuts[1:])):
            from_port, to_port = (link_id, start_m), (link_id, end_m)
            from_node, to_node = node_ids[from_port], node_ids[to_port]
            section_id = f"{link_id}[{index}]" if len(cuts) > 2 else link_id
            line = substring(shapes[link_id], start_m, end_m)
            coordinates = list(line.coords)
            if reference:
                coordinates = [
                    cvt_vissim_to_wgs1984(x, y, *reference) for x, y in coordinates
                ]

            # Connector shapes can start at a lane centerline away from the node.
            if coordinates[0] != node_coordinates[from_node]:
                coordinates.insert(0, node_coordinates[from_node])
            if coordinates[-1] != node_coordinates[to_node]:
                coordinates.append(node_coordinates[to_node])

            link_row = {
                "link_id": section_id,
                "name": links[link_id].get("@name", ""),
                "from_node_id": from_node,
                "to_node_id": to_node,
                "directed": True,
                "dir_flag": 1,
                "length": (end_m - start_m) / 1000,
                "lanes": 0 if is_pedestrian_area else lane_count,
                "geometry": LineString(coordinates).wkt,
                "vissim_link_id": link_id,
                **source_link_fields,
            }
            if link_id in profiles and (gradient_from_z or link_row["grade"] is None):
                profile = profiles[link_id]
                gain = profile.interpolate(end_m).z - profile.interpolate(start_m).z
                link_row["grade"] = _number(
                    100 * gain / (end_m - start_m), minimum=-100, maximum=100
                )
            link_rows.append(link_row)
            outgoing[from_port] = section_id
            incoming[to_port] = section_id
            if is_pedestrian_area:
                # Viswalk uses these widths to define the extent of the area.
                link_row.setdefault("facility_type", "pedestrian_area")
                if "row_width" not in link_row and None not in widths:
                    link_row["row_width"] = sum(
                        width for width in widths if width is not None
                    )
                continue
            for lane_number, width in enumerate(widths, start=1):
                vissim_lane = lane_count + 1 - lane_number
                lane_rows.append(
                    {
                        "lane_id": f"{section_id}_{vissim_lane}",
                        "link_id": section_id,
                        "lane_num": lane_number,
                        "width": width,
                        **lane_fields(lanes[link_id][vissim_lane - 1]),
                    }
                )
                if index:
                    movement_rows.append(
                        (
                            from_node,
                            incoming[from_port],
                            lane_number,
                            section_id,
                            lane_number,
                            "thru",
                            None,
                        )
                    )

    for link_id, (start, end) in connectors.items():
        movements = (
            (start, incoming[start.port], outgoing[link_id, 0.0]),
            (end, incoming[link_id, lengths[link_id]], outgoing[end.port]),
        )
        for attachment, inbound, outbound in movements:
            movement_rows.extend(
                (
                    node_ids[attachment.port],
                    inbound,
                    from_lane,
                    outbound,
                    to_lane,
                    None,
                    link_id,
                )
                for from_lane, to_lane in attachment.lane_pairs
            )

    movement = pd.DataFrame(
        movement_rows,
        columns=[
            "node_id",
            "ib_link_id",
            "start_ib_lane",
            "ob_link_id",
            "start_ob_lane",
            "type",
            "vissim_connector_id",
        ],
    )
    movement.insert(0, "mvmt_id", range(1, len(movement) + 1))
    movement["name"] = movement["vissim_connector_id"].map(
        {link_id: links[link_id].get("@name") for link_id in connectors}
    )
    config = {
        "dataset_name": inpx_data.get("@name") or source.stem,
        "short_length": "m",
        "long_length": "km",
        "speed": "km/h",
        "crs": "EPSG:4326" if reference else LOCAL_CRS,
        "geometry_field_format": "WKT",
    }
    tables = {
        "node": pd.DataFrame(node_rows),
        "link": pd.DataFrame(link_rows),
        "lane": pd.DataFrame(lane_rows),
        "movement": movement,
        "config": pd.DataFrame([config]),
    }
    tables = {
        name: table.reindex(columns=TABLE_COLUMNS[name])
        for name, table in tables.items()
    }
    if inc_fields:
        _append_inpx_fields(tables, links, lanes, shapes, reference)
        tables["node"] = tables["node"].join(
            pd.DataFrame(node_rows, columns=["vissim_link_id", "vissim_link_pos_m"])
        )
        if connectors:
            tables["movement"]["vissim_connector_id"] = movement["vissim_connector_id"]
        config_records = {
            "netPara",
            "simulation",
            "userDefinedAttributes",
            "vehicleTypes",
            "vehicleClasses",
            "desSpeedDistributions",
            "linkBehaviorTypes",
            "laneMarkingTypes",
            "levels",
        }
        config_source = {
            name: value
            for name, value in inpx_data.items()
            if name.startswith("@") or name in config_records
        }
        tables["config"] = tables["config"].assign(
            **source_fields(config_source, TABLE_COLUMNS["config"])
        )

    detectors = _inpx_records(inpx_data.get("detectors"), "detector")
    if controllers or detectors:
        tables.update(
            convert_signals(
                source,
                controllers,
                signal_heads,
                detectors,
                cuts_by_link,
                outgoing,
                tables,
                inc_fields=inc_fields,
            )
        )
    apply_location_controls(controls, incoming, tables, inc_fields)
    add_locations_and_zones(
        inpx_data, locations, cuts_by_link, outgoing, tables, inc_fields
    )
    add_node_metadata(
        inpx_data, cuts_by_link, node_ids, local_coordinates, tables, inc_fields
    )
    add_speed_fields(
        inpx_data, locations, cuts_by_link, lane_counts, outgoing, tables, inc_fields
    )
    add_use_fields(inpx_data, links, lanes, tables, inc_fields)
    if output_dir is None:
        output_dir = source.parent / "gmns_output"
    if output_dir:
        _write_tables(tables, Path(output_dir))
    return tables
