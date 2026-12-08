'''
##############################################################
# Created Date: Monday, April 14th 2025
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################
'''

import re
import warnings
from pathlib import Path
from xml.parsers.expat import ExpatError, errors as expat_errors

import geopandas as gpd
import pandas as pd
import xmltodict
from loguru import logger
from pyproj import CRS, Transformer
from shapely.geometry import LineString
from shapely.ops import linemerge, transform

# ignore RuntimeWarning, UserWarning
warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", category=UserWarning)

try:
    from .geocoding_vissim_coord import cvt_vissim_to_wgs1984
except ImportError:
    from geocoding_vissim_coord import cvt_vissim_to_wgs1984


SELECTED_INPX_FIELDS = {
    "@vissimVersion": None,
    "@version": None,
    "simulation": None,
    "netPara": None,
    "links": "link",
    "nodes": "node",

    "signalHeads": "signalHead",
    "signalControllers": "signalController",

    "laneMarkingTypes": "laneMarkingType",
    "levels": "level",
    "linkBehaviorTypes": "linkBehaviorType",

    "drivingBehaviors": "drivingBehavior",
    "occupancyDistributions": "occupancyDistribution",
    "pedestrianClasses": "pedestrianClass",
    "pedestrianTypes": "pedestrianType",
    "parkLotGrps": "parkLotGrp",
    "parkingLots": "parkingLot",
    "stopSigns": "stopSign",
    "vehicleClasses": "vehicleClass",
    "vehicleInputs": "vehicleInput",
    "vehicleTypes": "vehicleType",
    "walkingBehaviors": "walkingBehavior",
}

ADDITIONAL_INPX_FIELDS = {
    "anmDefaults": None,
    "areaBehaviorTypes": "areaBehaviorType",
    "backgroundImages": "backgroundImage",
    "colorDistributions": "colorDistribution",
    "conflictAreas": "conflictArea",
    "desAccelerationFunctions": "desAccelerationFunction",
    "desDecelerationFunctions": "desDecelerationFunction",
    "desSpeedDecisions": "desSpeedDecision",
    "desSpeedDistributions": "desSpeedDistribution",
    "detectors": "detector",
    "displayTypes": "displayType",
    "dynamicAssignment": None,
    "evaluation": None,
    "pedestrianCompositions": "pedestrianComposition",
    "locationDistributions": "locationDistribution",
    "maxAccelerationFunctions": "maxAccelerationFunction",
    "maxDecelerationFunctions": "maxDecelerationFunction",
    "model2D3DDistributions": "model2D3DDistribution",
    "models2D3D": "model2D3D",
    "powerDistributions": "powerDistribution",
    "reducedSpeedAreas": "reducedSpeedArea",
    "timeDistributions": "timeDistribution",
    "timeIntervalSets": "timeIntervalSet",
    "vehicleCompositions": "vehicleComposition",
    "vehicleRoutingDecisionsParking": "vehicleRoutingDecisionParking",
    "vehicleRoutingDecisionsStatic": "vehicleRoutingDecisionStatic",
    "weightDistributions": "weightDistribution",
}


def create_lane_geometries(link_geometry: str | list | LineString,
                           num_lanes: int,
                           lane_width: float | list[float]):
    """Derive lane centerlines from a WGS 84 link centerline.

    Args:
        link_geometry: A Shapely ``LineString`` or a sequence of at least two
            ``(longitude, latitude)`` pairs in WGS 84. The coordinate order
            defines the direction of travel. Parse WKT text with
            ``shapely.wkt.loads()`` to obtain a ``LineString``.
        num_lanes: Number of lanes to generate, at least one.
        lane_width: Positive width in meters. A scalar or one-element list
            applies to every lane. For individual widths, supply one per
            lane from right to left in the direction of travel. If a nonempty
            list has a different length, the function logs a warning and uses
            its first width for all lanes.

    Returns:
        A dictionary of WGS 84 ``LineString`` objects keyed by lane number.
        Lane 1 is the leftmost lane in the direction of travel. Sort the
        keys to iterate from left to right.

    Notes:
        The link is projected to a local metric coordinate system for the
        lane offsets. The resulting centerlines are transformed back to WGS 84.

    Raises:
        ValueError: The lane count is below one or a lane width in use is
            zero or negative.

    Example:
        >>> from vissim2gmns import create_lane_geometries
        >>> centerline = [(-111.935, 33.421), (-111.934, 33.421)]
        >>> lanes = create_lane_geometries(centerline, num_lanes=3, lane_width=[3.25, 3.5, 3.75])
        >>> sorted(lanes)
        [1, 2, 3]
        >>> lanes[1].geom_type
        'LineString'
    """

    if num_lanes < 1:
        raise ValueError("num_lanes must be at least 1.")

    if isinstance(lane_width, (int, float)):
        lane_widths = [float(lane_width)] * num_lanes
    else:
        lane_widths = [float(width) for width in lane_width]
        if len(lane_widths) == 1:
            lane_widths *= num_lanes
        elif len(lane_widths) != num_lanes:
            # use the first value if lane_width is a list but have different length with num_lanes
            lane_widths = [lane_widths[0]] * num_lanes
            logger.warning(f"  :Length of lane_width list does not match num_lanes. Using the first value {lane_widths[0]} for all lanes.")

    if any(width <= 0 for width in lane_widths):
        raise ValueError("All lane widths must be greater than 0.")

    if isinstance(link_geometry, LineString):
        link_line = link_geometry
    else:
        link_line = LineString(link_geometry)

    if len(link_line.coords) < 2:
        raise ValueError("link_geometry must contain at least two points.")

    centroid = link_line.centroid
    local_crs = CRS.from_proj4(
        f"+proj=aeqd +lat_0={centroid.y} +lon_0={centroid.x} +datum=WGS84 +units=m +no_defs"
    )
    to_local = Transformer.from_crs("EPSG:4326", local_crs, always_xy=True).transform
    to_wgs84 = Transformer.from_crs(local_crs, "EPSG:4326", always_xy=True).transform

    link_local = transform(to_local, link_line)
    lane_geometries = _offset_lane_geometries(link_local, lane_widths)
    return {
        lane_num: transform(to_wgs84, lane_geometry)
        for lane_num, lane_geometry in lane_geometries.items()
    }


def _offset_lane_geometries(
    link_local: LineString, lane_widths: list[float]
) -> dict[int, LineString]:
    """Offset a metric centerline using widths ordered from right to left."""
    lane_geometries = {}
    total_lane_width = sum(lane_widths)
    left_edge_offset = -total_lane_width / 2.0
    accumulated_width = 0.0

    for lane_idx, lane_width in enumerate(lane_widths):
        offset_distance = left_edge_offset + accumulated_width + lane_width / 2.0
        accumulated_width += lane_width

        if abs(offset_distance) < 1e-9:
            lane_local = link_local
        else:
            side = "left" if offset_distance > 0 else "right"
            lane_local = link_local.parallel_offset(
                abs(offset_distance),
                side,
                join_style=2,
            )

            if lane_local.geom_type == "MultiLineString":
                lane_local = linemerge(lane_local)
            if lane_local.geom_type != "LineString":
                lane_local = max(
                    (
                        geom
                        for geom in getattr(lane_local, "geoms", [])
                        if geom.geom_type == "LineString"
                    ),
                    key=lambda geom: geom.length,
                    default=link_local,
                )

        lane_geometries[len(lane_widths) - lane_idx] = lane_local

    return lane_geometries


def _read_inpx_network(path: str | Path) -> dict:
    """Read a Vissim network, allowing comments before the XML declaration."""
    try:
        with Path(path).open("rb") as inpx_file:
            try:
                root = xmltodict.parse(inpx_file, process_namespaces=True)
            except ExpatError as error:
                misplaced = expat_errors.codes[expat_errors.XML_ERROR_MISPLACED_XML_PI]
                if error.code != misplaced:
                    raise
                inpx_file.seek(0)
                xml = inpx_file.read()
                # Only skip XML whitespace and complete comments before the declaration.
                preamble = re.match(
                    rb"(?:\xef\xbb\xbf)?(?:[ \t\r\n]|<!--(?:[^-]|-(?!-))*-->)+"
                    rb"(?=<\?xml[ \t\r\n])",
                    xml,
                )
                if preamble is None:
                    raise
                root = xmltodict.parse(xml[preamble.end():], process_namespaces=True)
    except ExpatError as error:
        raise ValueError(f"Invalid XML in Vissim INPX file {path} ({error}).") from error
    return root.get("network") or {}


def _inpx_records(container: dict | None, tag: str) -> list[dict]:
    """Normalize XML elements that xmltodict makes a dict or a list."""
    records = (container or {}).get(tag)
    if isinstance(records, dict):
        return [records]
    if isinstance(records, list):
        return [record for record in records if isinstance(record, dict)]
    return []


def _inpx_link_points(link_id: str, link: dict) -> list[dict]:
    """Read the ordered points from current or legacy INPX link geometry."""
    geometry = link.get("geometry") or {}
    if "linkPolyPts" in geometry:
        points = (geometry["linkPolyPts"] or {}).get("linkPolyPoint")
    else:
        points = (geometry.get("points3D") or {}).get("point3D")
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError(f"Vissim link {link_id} needs at least two geometry points.")
    return points


def _inpx_link_lanes(link: dict) -> list[dict]:
    """Return a lane record for each lane element, including empty elements."""
    lanes = (link.get("lanes") or {}).get("lane", [])
    if not isinstance(lanes, list):
        lanes = [lanes]
    return [lane or {} for lane in lanes]


def extract_inpx_data(path_vissim_inpx: str, inc_fields: list = None) -> dict:
    """Read recognized XML records from a Vissim INPX network.

    Args:
        path_vissim_inpx: Path to the source INPX file.
        inc_fields: Use ``None`` for the default sections, ``"all"`` for all
            recognized sections, or a list of optional section names to add.
            Optional names include ``detectors``, ``conflictAreas``,
            ``desSpeedDecisions``, and ``reducedSpeedAreas``.

    Returns:
        A dictionary keyed by INPX section names such as ``links``, ``nodes``,
        and ``netPara``. XML attributes keep their ``@`` prefix. Within each
        section, multiple records are keyed by ``@no``, and a single record
        is returned directly.

    Raises:
        FileNotFoundError: The source INPX file is missing.
        ValueError: The source INPX file contains invalid XML.

    Example:
        >>> from vissim2gmns import extract_inpx_data
        >>> network = extract_inpx_data("network.inpx", inc_fields=["detectors"])
    """

    inpx_dict = {}
    root_network = _read_inpx_network(path_vissim_inpx)

    if not root_network:
        logger.error(f"  :Failed to extract network data from inpx file: {path_vissim_inpx}")
        return {}

    # use SELECTED_INPX_FIELDS as default fields to be extracted from inpx file,
    if inc_fields is None:
        INC_INPX_FIELDS = SELECTED_INPX_FIELDS
    elif inc_fields == "all":
        INC_INPX_FIELDS = {**SELECTED_INPX_FIELDS, **ADDITIONAL_INPX_FIELDS}
    else:
        ALL_INPX_FIELDS = {**SELECTED_INPX_FIELDS, **ADDITIONAL_INPX_FIELDS}
        INC_INPX_FIELDS = {
            **SELECTED_INPX_FIELDS,
            **{
                field: ADDITIONAL_INPX_FIELDS[field]
                for field in inc_fields
                if field in ALL_INPX_FIELDS
            },
        }

    # add vissim version
    for each_field in INC_INPX_FIELDS:

        # skip fields that are not in the inpx file
        field_data = root_network.get(each_field, {})
        if not field_data:
            continue

        # load the field data into the inpx_dict
        if INC_INPX_FIELDS[each_field]:
            each_field_data = field_data.get(INC_INPX_FIELDS[each_field], {})

            # only one item within the field
            if isinstance(each_field_data, dict):
                inpx_dict[each_field] = each_field_data
            # multiple items within the field
            elif isinstance(each_field_data, list):
                # record the data by no attribute of each field
                inpx_dict[each_field] = {}
                for each_item in each_field_data:
                    item_id = each_item.get("@no", None)
                    if item_id is not None:
                        inpx_dict[each_field][item_id] = each_item
                    else:
                        logger.warning(f"  :Failed to extract {each_field} data from inpx file: {path_vissim_inpx}. Missing @no attribute in one of the items.")
        else:
            inpx_dict[each_field] = field_data

    return inpx_dict


# @func_running_time
@logger.catch
def vissim_inpx(filename_inpx: str | Path,
                output_dir: str | Path | None = None,
                *,
                inc_fields: list = None,
                save_csv: bool = True,
                save_geojson: bool = False,
                save_shp: bool = False,
                return_dict: bool = True,
                **kwargs) -> dict:
    """Export Vissim link and lane layers in WGS 84.

    The exporter accepts current and legacy link geometry and includes empty
    connector lane elements in the lane layer.

    Args:
        filename_inpx: Path to the Vissim INPX file.
        output_dir: Destination for exported files. Defaults to the ``output``
            subfolder of the INPX file's directory. Pass an empty string for an
            in-memory conversion.
        inc_fields: Optional INPX sections to read. See :func:`~vissim2gmns.extract_inpx_data`
            for the accepted values.
        save_csv: Write CSV files. Defaults to ``True``.
        save_geojson: Write GeoJSON files. Defaults to ``False``.
        save_shp: Write shapefiles. Defaults to ``False``.
        return_dict: Return the extracted data and generated lanes. Defaults to ``True``.
        **kwargs: Legacy format options ``isCsv``, ``isGeojson``, ``isShp``,
            and ``save_vsv``.

    Example:
        >>> from vissim2gmns import vissim_inpx
        >>> inpx = vissim_inpx("network.inpx", output_dir="")
        >>> layers = vissim_inpx("network.inpx", output_dir="gis_output", save_geojson=True)

    Returns:
        The INPX dictionary with a ``lanes`` entry, or ``None`` if
        ``return_dict=False``.
    """

    source = Path(filename_inpx)
    inpx_dict = extract_inpx_data(str(source), inc_fields=inc_fields)

    # extract refPoint coordinates from inpx file
    ref_point_map = inpx_dict.get("netPara", {}).get("refPointMap", {})
    ref_point_net = inpx_dict.get("netPara", {}).get("refPointNet", {})
    x_refmap = float(ref_point_map.get("@x"))
    y_refmap = float(ref_point_map.get("@y"))
    x_refnet = float(ref_point_net.get("@x"))
    y_refnet = float(ref_point_net.get("@y"))

    # Extract link data from inpx file and convert the coordinates to lonlat
    inpx_links = inpx_dict.get("links", {})
    lanes_dict = {}

    for link_id, link_data in inpx_links.items():
        # extract link geometry and convert to lonlat coordinates
        points_lst = []
        for point in _inpx_link_points(link_id, link_data):
            vissim_x = float(point.get("@x"))
            vissim_y = float(point.get("@y"))
            lon, lat = cvt_vissim_to_wgs1984(vissim_x, vissim_y,
                                             x_refmap, y_refmap,
                                             x_refnet, y_refnet)
            points_lst.append((lon, lat))

        link_data["geom"] = LineString(points_lst)

        link_lanes = _inpx_link_lanes(link_data)
        if not link_lanes:
            continue

        num_lanes = len(link_lanes)
        link_data["num_lanes"] = num_lanes
        if num_lanes == 1:
            lane_geometries = {1: link_data["geom"]}
        else:
            lane_widths = [float(lane.get("@width", 3.0)) for lane in link_lanes]
            lane_geometries = create_lane_geometries(
                link_data["geom"], num_lanes, lane_widths
            )
            link_data["geom"] = linemerge(list(lane_geometries.values()))

        for lane_index, lane_data in enumerate(link_lanes, start=1):
            lane_id = f"{link_id}_{lane_index}"
            lane_data.update(
                link_id=link_id,
                lane_index=lane_index,
                lane_id=lane_id,
                geom=lane_geometries[lane_index],
            )
            lanes_dict[lane_id] = lane_data

    # remove geometry and lanes attribute from inpx_links, since they are not needed in the final output
    for link_id, link_data in inpx_links.items():
        link_data.pop("geometry", None)
        link_data.pop("lanes", None)

    # create line series
    df_links = pd.DataFrame.from_dict(inpx_links, orient="index").reset_index(drop=True)
    df_lanes = pd.DataFrame.from_dict(lanes_dict, orient="index").reset_index(drop=True)

    # line_series = gpd.GeoSeries(link_linestring_lst)
    # line_df = gpd.GeoDataFrame({"geometry": line_series}, crs="EPSG:4326")

    gdf_links = gpd.GeoDataFrame(df_links, geometry="geom", crs="EPSG:4326")
    gdf_lanes = gpd.GeoDataFrame(df_lanes, geometry="geom", crs="EPSG:4326")

    # add link id column at the first column
    gdf_links.insert(0, "link_id", gdf_links["@no"])
    # rename num_lanes to lanes to match with GMNS link standards
    gdf_links.rename(columns={"num_lanes": "lanes"}, inplace=True)
    # add lane_num from lane_index column in gdf_lanes to match with GMNS lane standards.
    gdf_lanes.insert(1, "lane_num", gdf_lanes["lane_index"])
    # rename @width to width in gdf_lanes
    gdf_lanes.rename(columns={"@width": "width"}, inplace=True)
    # order columns in gdf_lanes to have first columns as lane_id, link_id, lane_num, and then the rest of the columns
    lane_cols = gdf_lanes.columns.tolist()
    lane_cols = [col for col in lane_cols if col not in ["lane_id", "link_id", "lane_num", "width"]]
    gdf_lanes = gdf_lanes.reindex(
        columns=["lane_id", "link_id", "lane_num", "width", *lane_cols]
    )

    if output_dir is None:
        output_dir = source.parent / "output"
    if output_dir:
        save_csv = kwargs.get("isCsv", kwargs.get("save_vsv", save_csv))
        save_geojson = kwargs.get("isGeojson", save_geojson)
        save_shp = kwargs.get("isShp", save_shp)

        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        link_stem = f"{source.stem}_inpx_links"
        lane_stem = f"{source.stem}_inpx_lanes"

        # save to csv file
        if save_csv:
            gdf_links.to_csv(output_dir / f"{link_stem}.csv", index=False)
            gdf_lanes.to_csv(output_dir / f"{lane_stem}.csv", index=False)
            logger.info(f"Successfully saved inpx file to csv: {output_dir}")

        # save to geojson file
        if save_geojson:
            gdf_links.to_file(output_dir / f"{link_stem}.geojson", driver="GeoJSON")
            gdf_lanes.to_file(output_dir / f"{lane_stem}.geojson", driver="GeoJSON")
            logger.info(f"Successfully saved inpx file to geojson: {output_dir}")

        # save to shapefile
        if save_shp:
            gdf_links.to_file(output_dir / f"{link_stem}.shp", driver="ESRI Shapefile")
            gdf_lanes.to_file(output_dir / f"{lane_stem}.shp", driver="ESRI Shapefile")
            logger.info(f"Successfully saved inpx file to shapefile: {output_dir}")

    # add lanes data to inpx_dict
    inpx_dict["lanes"] = lanes_dict

    if return_dict:
        return inpx_dict

if __name__ == "__main__":
    filename_inpx = r"datasets\aveiro_port_net\Aveiro_Port_Train_Network_25_03_2026.inpx"
    inpx_dict = vissim_inpx(filename_inpx, output_dir=Path.cwd())
