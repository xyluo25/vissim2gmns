"""Locate Vissim routes and measurements on a supplied SUMO network."""

import argparse
import json
import os
import sys
from itertools import groupby
from math import ceil, hypot, isfinite
from pathlib import Path
from xml.etree import ElementTree as ET

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from vissim2gmns.func_lib.geocoding_vissim_coord import cvt_vissim_to_wgs1984

if "SUMO_HOME" in os.environ:
    sys.path.append(str(Path(os.environ["SUMO_HOME"]) / "tools"))

from sumolib.net import Net, readNet  # noqa: E402
from sumolib.route import mapTrace  # noqa: E402


MATCH_RADIUS_M = 20.0
MIN_COVERAGE = 0.8


def _endpoint_link(endpoint: ET.Element) -> str:
    return endpoint.get("link") or endpoint.attrib["lane"].split()[0]


class _ReferenceMatcher:
    """Project source stations into the coordinate system of the reference."""

    def __init__(self, inpx: ET.Element, reference: Net) -> None:
        self.reference = reference
        self.links = {link.attrib["no"]: link for link in inpx.findall("./links/link")}
        self.lines = {}
        for link_id, link in self.links.items():
            points = [
                (float(point.attrib["x"]), float(point.attrib["y"]))
                for point in link.findall("./geometry/linkPolyPts/*")
            ]
            if len(points) >= 2:
                self.lines[link_id] = LineString(points)
        self.reference_shapes = {
            edge.getID(): LineString(edge.getShape())
            for edge in reference.getEdges()
            if len(edge.getShape()) >= 2
        }
        self.connections = {
            (edge.getID(), successor.getID())
            for edge in reference.getEdges()
            for successor in edge.getOutgoing()
        }
        coordinates = tuple(
            float(point.attrib[axis])
            for tag in ("refPointMap", "refPointNet")
            if (point := inpx.find(f"./netPara/{tag}")) is not None
            for axis in ("x", "y")
        )
        self.georeference = None
        if (
            len(coordinates) == 4
            and all(map(isfinite, coordinates))
            and coordinates[:2] != coordinates[2:]
        ):
            self.georeference = coordinates
        if reference.hasGeoProj() != (self.georeference is not None):
            raise ValueError(
                "The INPX and reference network need geographic coordinates or a shared local coordinate system."
            )
        self.offset = reference.getLocationOffset()

    def _project(self, point: Point) -> tuple[float, float]:
        if self.georeference is not None:
            lon, lat = cvt_vissim_to_wgs1984(point.x, point.y, *self.georeference)
            return self.reference.convertLonLat2XY(lon, lat)
        return (point.x + self.offset[0], point.y + self.offset[1])

    def _nearby(self, point: tuple[float, float]):
        return self.reference.getNeighboringEdges(
            *point, MATCH_RADIUS_M, includeJunctions=False
        )

    def validate_coverage(self) -> None:
        covered = sampled = 0
        for link_id, line in self.lines.items():
            link = self.links[link_id]
            if link.find("fromLinkEndPt") is not None or link.get(
                "name", ""
            ).startswith(":"):
                continue
            intervals = max(1, ceil(line.length / 25))
            for index in range(intervals):
                point = line.interpolate((index + 0.5) / intervals, normalized=True)
                covered += bool(self._nearby(self._project(point)))
                sampled += 1
        if not sampled or covered / sampled < MIN_COVERAGE:
            raise ValueError(
                f"The SUMO reference covers {covered} of {sampled} sampled INPX road points "
                f"within {MATCH_RADIUS_M:g} m. Check the network extent and coordinate references."
            )

    def _route_trace(
        self, decision: ET.Element, route: ET.Element, input_links: set[str]
    ) -> list[tuple[float, float]]:
        source_ids = [
            decision.attrib["link"],
            *(ref.attrib["key"] for ref in route.findall(".//intObjectRef")),
            route.attrib["destLink"],
        ]
        source_ids = [link_id for link_id, _ in groupby(source_ids)]
        if any(link_id not in self.lines for link_id in source_ids):
            return []

        trace = []
        for index, link_id in enumerate(source_ids):
            line = self.lines[link_id]
            start, finish = 0.0, line.length
            if index:
                arrival = self.links[source_ids[index - 1]].find("toLinkEndPt")
                if arrival is not None and _endpoint_link(arrival) == link_id:
                    start = float(arrival.attrib["pos"])
            elif link_id not in input_links:
                start = float(decision.get("pos", "0"))
            if index < len(source_ids) - 1:
                departure = self.links[source_ids[index + 1]].find("fromLinkEndPt")
                if departure is not None and _endpoint_link(departure) == link_id:
                    finish = float(departure.attrib["pos"])
            elif route.get("destPos"):
                finish = float(route.attrib["destPos"])
            start = max(0.0, min(start, line.length))
            finish = max(start, min(finish, line.length))
            intervals = max(1, ceil((finish - start) / 5))
            for step in range(intervals + 1):
                point = self._project(
                    line.interpolate(start + (finish - start) * step / intervals)
                )
                if not trace or point != trace[-1]:
                    trace.append(point)
        return trace

    def map_route(
        self, decision: ET.Element, route: ET.Element, input_links: set[str]
    ) -> tuple[list[str], bool]:
        trace = self._route_trace(decision, route, input_links)
        covered_indices = [
            index for index, point in enumerate(trace) if self._nearby(point)
        ]
        if not covered_indices:
            return [], False
        first, last = covered_indices[0], covered_indices[-1]
        trimmed_start, trimmed_end = first > 0, last < len(trace) - 1
        trace = trace[first : last + 1]
        mapped = mapTrace(
            trace, self.reference, MATCH_RADIUS_M, fillGaps=150, direction=True
        )
        edge_ids = [edge_id for edge_id, _ in groupby(edge.getID() for edge in mapped)]
        if (
            not edge_ids
            or any(edge_id not in self.reference_shapes for edge_id in edge_ids)
            or any(pair not in self.connections for pair in zip(edge_ids, edge_ids[1:]))
        ):
            return [], False
        # A reference can cover a smaller study area than the INPX.
        if (trimmed_start and mapped[0].getIncoming()) or (
            trimmed_end and mapped[-1].getOutgoing()
        ):
            return [], False
        if (
            self.reference_shapes[edge_ids[0]].distance(Point(trace[0]))
            > MATCH_RADIUS_M
            or self.reference_shapes[edge_ids[-1]].distance(Point(trace[-1]))
            > MATCH_RADIUS_M
        ):
            return [], False
        geometry = unary_union([self.reference_shapes[edge_id] for edge_id in edge_ids])
        if (
            sum(geometry.distance(Point(point)) <= MATCH_RADIUS_M for point in trace)
            / len(trace)
            < MIN_COVERAGE
        ):
            return [], False
        return edge_ids, trimmed_start or trimmed_end

    def map_station(
        self, link_id: str, station: float, lane_index: int | None = None
    ) -> list[tuple[str, float]]:
        source = self.lines.get(link_id)
        if source is None:
            return []
        station = max(0.0, min(station, source.length))
        position = self._project(source.interpolate(station))
        before = self._project(source.interpolate(max(0.0, station - 0.5)))
        after = self._project(source.interpolate(min(source.length, station + 0.5)))
        direction = after[0] - before[0], after[1] - before[1]
        point = Point(position)
        best_distance = MATCH_RADIUS_M
        best_lanes = []
        for edge, _ in self._nearby(position):
            shape = self.reference_shapes[edge.getID()]
            closest = shape.project(point)
            a = shape.interpolate(max(0.0, closest - 0.5))
            b = shape.interpolate(min(shape.length, closest + 0.5))
            heading = direction[0] * (b.x - a.x) + direction[1] * (b.y - a.y)
            if hypot(*direction) > 1e-6 and heading <= 0:
                continue
            mapped_lanes = []
            for lane in edge.getLanes():
                if lane_index is not None and lane.getIndex() != lane_index:
                    continue
                lane_shape = LineString(lane.getShape())
                offset = lane_shape.project(point, normalized=True) * lane.getLength()
                distance = lane_shape.distance(point)
                mapped_lanes.append((lane.getID(), offset, distance))
            if mapped_lanes:
                distance = min(distance for _, _, distance in mapped_lanes)
                if distance < best_distance:
                    best_distance = distance
                    best_lanes = [
                        (lane_id, offset) for lane_id, offset, _ in mapped_lanes
                    ]
        return best_lanes


def write_reference_mappings(source: Path, reference: Path, output: Path) -> None:
    """Write route and detector mappings for one established SUMO network."""
    inpx = ET.parse(source).getroot()
    matcher = _ReferenceMatcher(inpx, readNet(str(reference)))
    matcher.validate_coverage()
    input_links = {
        entry.attrib["link"] for entry in inpx.findall("./vehicleInputs/vehicleInput")
    }
    routes = {}
    trimmed_routes = []
    for decision in inpx.findall(
        "./vehicleRoutingDecisionsStatic/vehicleRoutingDecisionStatic"
    ):
        for route in decision.findall(".//vehicleRouteStatic"):
            route_id = f"vissim_{decision.attrib['no']}_{route.attrib['no']}"
            path, trimmed = matcher.map_route(decision, route, input_links)
            routes[route_id] = path
            if trimmed:
                trimmed_routes.append(route_id)
    if trimmed_routes:
        print(
            f"Warning: Trimmed {len(trimmed_routes)} Vissim routes at the SUMO reference boundary: "
            + ", ".join(trimmed_routes),
            file=sys.stderr,
        )

    induction = {}
    for detector in inpx.findall("./dataCollectionPoints/dataCollectionPoint"):
        link_id, lane = detector.attrib["lane"].split()
        induction[detector.attrib["no"]] = matcher.map_station(
            link_id, float(detector.attrib["pos"]), int(lane) - 1
        )
    travel_times = {}
    for measurement in inpx.findall(
        "./vehicleTravelTimeMeasurements/vehicleTravelTimeMeasurement"
    ):
        travel_times[measurement.attrib["no"]] = [
            matcher.map_station(endpoint.attrib["link"], float(endpoint.attrib["pos"]))
            for tag in ("start", "end")
            if (endpoint := measurement.find(tag)) is not None
        ]
    output.write_text(
        json.dumps(
            {"routes": routes, "induction": induction, "travel_times": travel_times}
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-V", type=Path, required=True)
    parser.add_argument("-S", type=Path, required=True)
    parser.add_argument("-o", type=Path, required=True)
    args = parser.parse_args()
    write_reference_mappings(args.V, args.S, args.o)
