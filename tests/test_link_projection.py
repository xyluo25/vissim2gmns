import pytest
from pyproj import Geod
from shapely.geometry import LineString, MultiLineString

from vissim2gmns import point_on_wkt_link_by_distance


COORDINATES = [(0, 0), (0.002, 0), (0.002, 0.001)]


@pytest.mark.parametrize(
    "link",
    [
        pytest.param(LineString(COORDINATES).wkt, id="wkt"),
        pytest.param(LineString(COORDINATES), id="line-string"),
        pytest.param(
            MultiLineString([COORDINATES[:2], COORDINATES[1:]]),
            id="mergeable-multi-line-string",
        ),
    ],
)
def test_measures_from_the_selected_endpoint_across_segments(link):
    geod = Geod(ellps="WGS84")
    start, bend, end = COORDINATES
    last_segment_length = geod.inv(*bend, *end)[2]
    expected_from_start = geod.fwd(*start, 90, 45)[:2]
    expected_from_end = geod.fwd(*bend, 270, 45)[:2]

    from_start = point_on_wkt_link_by_distance(link, 45)
    from_end = point_on_wkt_link_by_distance(
        link, last_segment_length + 45, start_end="end"
    )

    assert (from_start.x, from_start.y) == pytest.approx(expected_from_start)
    assert (from_end.x, from_end.y) == pytest.approx(expected_from_end)


@pytest.mark.parametrize(
    "start_end, distance, expected",
    [
        ("start", 0, COORDINATES[0]),
        ("end", 0, COORDINATES[-1]),
        ("end", -25, COORDINATES[-1]),
        ("start", 2_000, COORDINATES[-1]),
        ("end", 2_000, COORDINATES[0]),
    ],
)
def test_distances_clamp_to_the_endpoints(start_end, distance, expected):
    point = point_on_wkt_link_by_distance(
        LineString(COORDINATES), distance, start_end=start_end
    )

    assert (point.x, point.y) == expected


def test_rejects_invalid_start_end():
    with pytest.raises(ValueError, match="start_end must be 'start' or 'end'"):
        point_on_wkt_link_by_distance(LineString(COORDINATES), 10, start_end="middle")
