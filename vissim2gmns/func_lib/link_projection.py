"""
##############################################################
# Created Date: Thursday, April 9th 2026
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################
"""

from loguru import logger
from shapely import wkt
from shapely.geometry import Point, LineString, MultiLineString
from shapely.ops import linemerge
from pyproj import Geod


def point_on_wkt_link_by_distance(
    link_geom: str | LineString | MultiLineString,
    distance_in_meters: float,
    *,
    start_end: str = "start",
) -> Point:
    """Generate a WGS84 point a given distance from a link endpoint.

    Args:
        link_geom: A WKT or Shapely LINESTRING or mergeable MULTILINESTRING.
        distance_in_meters: Distance in meters along the link from the selected endpoint.
        start_end: Measure from the first coordinate with ``"start"`` or the
            last coordinate with ``"end"``. The default is ``"start"``.

    Notes:
        A MultiLineString is merged before choosing the endpoint. Distances
        are geodesic and clamp to the selected endpoint at zero or below and
        to the opposite endpoint beyond the full link length.

    Example:
        >>> import vissim2gmns as vg
        >>> link_wkt = "LINESTRING (-111.935 33.421, -111.934 33.422, -111.933 33.423)"
        >>> distance_in_meters = 120
        >>> pt = vg.point_on_wkt_link_by_distance(link_wkt, distance_in_meters, start_end="start")
        >>> print(pt)         # POINT (lon lat)
        >>> print(pt.wkt)     # WKT format
        >>> print(pt.x, pt.y)  # longitude, latitude

    Returns:
        Point: A Shapely Point object representing the location on the link at the specified distance.

    Raises:
        ValueError: If ``start_end`` is invalid or the geometry cannot form a
            LineString with at least two coordinates.
    """

    if start_end not in ("start", "end"):
        raise ValueError("start_end must be 'start' or 'end'.")

    if distance_in_meters < 0:
        distance_in_meters = 0
        logger.warning("Distance cannot be negative. Set to 0.")

    geom = wkt.loads(link_geom) if isinstance(link_geom, str) else link_geom

    # Support LINESTRING and mergeable MULTILINESTRING
    if isinstance(geom, MultiLineString):
        geom = linemerge(geom)

    if not isinstance(geom, LineString):
        raise ValueError("Input WKT must be a LINESTRING or mergeable MULTILINESTRING.")

    coords = list(geom.coords)
    if len(coords) < 2:
        raise ValueError("Line must contain at least two coordinates.")

    if start_end == "end":
        coords.reverse()

    if distance_in_meters == 0:
        x0, y0 = coords[0]
        return Point(x0, y0)

    geod = Geod(ellps="WGS84")
    accumulated = 0.0

    for i in range(len(coords) - 1):
        lon1, lat1 = coords[i]
        lon2, lat2 = coords[i + 1]

        az12, az21, seg_len = geod.inv(lon1, lat1, lon2, lat2)

        if accumulated + seg_len >= distance_in_meters:
            remaining = distance_in_meters - accumulated
            lon, lat, _ = geod.fwd(lon1, lat1, az12, remaining)
            return Point(lon, lat)

        accumulated += seg_len

    # Clamp distances beyond the link to the opposite endpoint.
    return Point(coords[-1])


if __name__ == "__main__":
    link_wkt = "LINESTRING (-111.935 33.421, -111.934 33.422, -111.933 33.423)"
    distance_in_meters = 120

    pt = point_on_wkt_link_by_distance(link_wkt, distance_in_meters)

    print(pt)  # POINT (lon lat)
    print(pt.wkt)  # WKT format
    print(pt.x, pt.y)  # longitude, latitude
