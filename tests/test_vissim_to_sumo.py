import shutil
import subprocess
from collections import defaultdict
from importlib.util import find_spec
from itertools import groupby
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from pyproj import Proj

from vissim2gmns import cvt_vissim_to_wgs1984

if find_spec("vissim2gmns.vissim2sumo") is None:
    pytest.skip("requires the legacy Vissim-to-SUMO converter", allow_module_level=True)

from vissim2gmns.vissim2sumo import VISSIM2SUMO, _vissim2sumo  # noqa: E402
from vissim2gmns.vissim2sumo._link_topology import native_topology_is_complete  # noqa: E402

SAMPLE = (
    Path(__file__).resolve().parents[1]
    / "datasets"
    / "one_intersection"
    / "xl_002_001.inpx"
)
AVEIRO = (
    SAMPLE.parents[1] / "aveiro_port_net" / "Aveiro_Port_Train_Network_25_03_2026.inpx"
)
SIGNAL_PROGRAM = """\
<sc id="1">
    <signaldisplays>
        <display id="10" name="red" state="RED"/>
        <display id="20" name="green" state="GREEN"/>
        <display id="30" name="amber" state="AMBER"/>
    </signaldisplays>
    <signalsequences><signalsequence id="1" name="red-green-amber"/></signalsequences>
    <sgs/>
    <progs>
        <prog id="1" name="cycle" cycletime="60000">
            <sgs>
                <sg sg_id="1" signal_sequence="1">
                    <fixedstates><fixedstate display="30" duration="5000"/></fixedstates>
                    <cmds><cmd display="10" begin="0"/><cmd display="20" begin="30000"/></cmds>
                </sg>
            </sgs>
        </prog>
    </progs>
</sc>
"""


def test_reports_missing_sumo(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SUMO_HOME", raising=False)
    monkeypatch.setattr(_vissim2sumo.shutil, "which", lambda *args, **kwargs: None)
    source = tmp_path / "model.inpx"
    source.write_text("<network/>", encoding="utf-8")
    destination = tmp_path / "SUMO output"

    assert VISSIM2SUMO(source, output_dir=destination).vissim_to_sumo() is None
    assert "Install Eclipse SUMO" in capsys.readouterr().out
    assert not destination.exists()


def test_failed_stage_keeps_previous_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(
        _vissim2sumo.shutil, "which", lambda *args, **kwargs: "netconvert"
    )
    source = tmp_path / "model.inpx"
    source.write_text(
        '<network><links><link no="1"><lanes><lane/></lanes></link></links></network>',
        encoding="utf-8",
    )
    network = tmp_path / "model.net.xml"
    network.write_text("<net/>", encoding="utf-8")
    sumo_config = tmp_path / "model.sumocfg"
    sumo_config.write_text("<configuration/>", encoding="utf-8")

    def run_tool(command, **kwargs):
        if "--output-file" in command:
            output = Path(command[-1])
            output.write_text(
                '<net><edge id="1"><lane/></edge></net>', encoding="utf-8"
            )
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        elif "convert_detectors2SUMO.py" in command[3]:
            raise subprocess.CalledProcessError(
                1, command, stderr="Detector input error"
            )
        elif "tls_vissimXML2SUMOnet_update.py" in command[3]:
            output = Path(command[-1] + ".net.xml")
        else:
            output = Path(command[-1])
        output.write_text("<staged/>", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(_vissim2sumo.subprocess, "run", run_tool)
    with pytest.raises(
        RuntimeError, match=r"Detector conversion failed[\s\S]*Detector input error"
    ):
        VISSIM2SUMO(source).vissim_to_sumo()

    assert network.read_text(encoding="utf-8") == "<net/>"
    assert sumo_config.read_text(encoding="utf-8") == "<configuration/>"
    assert set(tmp_path.iterdir()) == {source, network, sumo_config}


def test_skips_inpx_without_links(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(
        _vissim2sumo.shutil, "which", lambda *args, **kwargs: "netconvert"
    )
    source = tmp_path / "pedestrian area.inpx"
    source.write_text("<network><areas><area/></areas></network>", encoding="utf-8")
    output_dir = tmp_path / "output"

    assert VISSIM2SUMO(source, output_dir=output_dir).vissim_to_sumo() is None
    assert "contains pedestrian areas but no Vissim links" in caplog.text
    assert not output_dir.exists()


def test_legacy_netconvert_retries_with_translated_conflict_areas(
    tmp_path, monkeypatch
):
    source = tmp_path / "model.inpx"
    source_xml = """\
<network>
    <conflictAreas>
        <conflictArea linkA="1" linkB="2" visibLinkA="40" status="AHASRIGHTOFWAY"/>
        <conflictArea linkA="3" linkB="4" visibLinkB="60" status="BHASRIGHTOFWAY"/>
        <conflictArea linkA="5" linkB="6" status="PASSIVE"/>
        <conflictArea link1="7" link2="8" status="UNDETERMINED"/>
    </conflictAreas>
</network>
"""
    source.write_text(source_xml, encoding="utf-8")
    staging = tmp_path / "staging"
    staging.mkdir()
    network = staging / "imported-net.xml"
    attempts = []

    def run_netconvert(command, **kwargs):
        source_path = Path(command[2])
        attempts.append(source_path)
        if source_path == source:
            raise subprocess.CalledProcessError(
                1,
                command,
                stderr="Error: Attribute 'link1' is missing in definition of a conflictArea.",
            )
        network.write_text("<net/>", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(_vissim2sumo.subprocess, "run", run_netconvert)
    _vissim2sumo._import_vissim_network("netconvert", source, network, {})

    compatible_source = staging / source.name
    assert attempts == [source, compatible_source]
    assert source.read_text(encoding="utf-8") == source_xml
    conflicts = ET.parse(compatible_source).findall("./conflictAreas/conflictArea")
    assert [area.attrib for area in conflicts] == [
        {"link1": "1", "link2": "2", "visibLink1": "40", "status": "TWOYIELDSONE"},
        {"link1": "3", "link2": "4", "visibLink2": "60", "status": "ONEYIELDSTWO"},
        {"link1": "5", "link2": "6", "status": "PASSIVE"},
        {"link1": "7", "link2": "8", "status": "UNDETERMINED"},
    ]


@pytest.mark.parametrize(
    ("map_reference", "reason"),
    [
        ("", "refPointMap"),
        ('<refPointMap x="0" y="0"/>', "reference points are identical"),
        ('<refPointMap x="nan" y="0"/>', "coordinates must be finite"),
    ],
)
def test_invalid_georeference_keeps_local_coordinates(
    tmp_path, caplog, map_reference, reason
):
    source = tmp_path / "model.inpx"
    source.write_text(
        f'<network version="701"><netPara>{map_reference}'
        '<refPointNet x="0" y="0"/></netPara></network>',
        encoding="utf-8",
    )
    network = tmp_path / "model.net.xml"
    local_net = '<net><location netOffset="1,2" projParameter="!"/></net>'
    network.write_text(local_net, encoding="utf-8")

    _vissim2sumo._georeference_network(source, network)

    assert reason in caplog.text
    assert network.read_text(encoding="utf-8") == local_net


def test_native_topology_detects_partial_lane_connections(tmp_path):
    inpx = ET.fromstring(
        """<network><links>
        <link no="1"><lanes><lane/><lane/></lanes></link>
        <link no="2"><lanes><lane/><lane/></lanes></link>
        <link no="3">
            <fromLinkEndPt lane="1 1" pos="20"/>
            <lanes><lane/><lane/></lanes>
            <toLinkEndPt lane="2 1" pos="0"/>
        </link>
        </links></network>"""
    )
    network = tmp_path / "native.net.xml"
    net = ET.fromstring(
        """<net>
        <edge id="1[1]"><lane/><lane/></edge>
        <edge id="2"><lane/><lane/></edge>
        <connection from="1[1]" to="2" fromLane="0" toLane="0"/>
        </net>"""
    )
    ET.ElementTree(net).write(network)
    assert not native_topology_is_complete(inpx, network)
    ET.SubElement(
        net,
        "connection",
        attrib={"from": "1[1]", "to": "2", "fromLane": "1", "toLane": "1"},
    )
    ET.ElementTree(net).write(network)
    assert native_topology_is_complete(inpx, network)


@pytest.mark.skipif(
    not (shutil.which("netconvert") and shutil.which("sumo")),
    reason="requires the SUMO binaries",
)
@pytest.mark.parametrize("with_timing", [False, True], ids=["missing-sig", "with-sig"])
def test_intersection_simulation(tmp_path, caplog, with_timing):
    inpx = ET.parse(SAMPLE)
    point_group = ET.SubElement(inpx.getroot(), "dataCollectionPoints")
    ET.SubElement(
        point_group, "dataCollectionPoint", no="1", name="Entrée", lane="1 1", pos="10"
    )
    measurements = ET.SubElement(inpx.getroot(), "vehicleTravelTimeMeasurements")
    measurement = ET.SubElement(measurements, "vehicleTravelTimeMeasurement", no="1")
    ET.SubElement(measurement, "start", link="1", pos="10")
    ET.SubElement(measurement, "end", link="1", pos="40")
    source = tmp_path / "test intersection.inpx"
    output_dir = tmp_path / "SUMO output" if with_timing else None
    if with_timing:
        (tmp_path / "xl_0021.sig").write_text(SIGNAL_PROGRAM, encoding="utf-8")
        inpx.find("./netPara/refPointNet").attrib.update({"x": "32.5", "y": "-48.0"})
    inpx.write(source, encoding="utf-8", xml_declaration=True)

    converted_path = VISSIM2SUMO(source, output_dir=output_dir).vissim_to_sumo()
    assert converted_path is not None
    network = Path(converted_path)
    assert network == (output_dir or tmp_path) / "test intersection.net.xml"
    routes = network.with_name("test intersection.rou.xml")
    detectors = network.with_name("test intersection.add.xml")
    sumo_config = network.with_name("test intersection.sumocfg")
    assert {
        entry.tag: entry.get("value")
        for entry in ET.parse(sumo_config).findall("./input/*")
    } == {
        "net-file": network.name,
        "route-files": routes.name,
        "additional-files": detectors.name,
    }

    net = ET.parse(network).getroot()
    location = net.find("location")
    assert location is not None
    projection = Proj(location.attrib["projParameter"])
    offset_x, offset_y = map(float, location.attrib["netOffset"].split(","))
    reference = tuple(
        float(inpx.find(f"./netPara/{point}").attrib[axis])
        for point in ("refPointMap", "refPointNet")
        for axis in ("x", "y")
    )
    connections = {
        (element.attrib["from"], element.attrib["to"]): element
        for element in net.findall("connection")
        if not element.attrib["from"].startswith(":")
    }
    source_connectors = inpx.findall("./links/link[fromLinkEndPt]")
    turns = {
        (
            f"{connector.find('fromLinkEndPt').attrib['lane'].split()[0]}[0]",
            f"{connector.find('toLinkEndPt').attrib['lane'].split()[0]}[1]",
        ): connector
        for connector in source_connectors
    }
    assert connections.keys() == turns.keys() | {
        (f"{link}[0]", f"{link}[1]") for link in ("1", "2", "3", "4")
    }
    edges = {edge.attrib["id"]: edge for edge in net.findall("edge")}
    junctions = {edges[start].attrib["to"] for start, _ in connections}
    assert len(junctions) == 1
    assert {edges[finish].attrib["from"] for _, finish in connections} == junctions
    for (start, finish), connection in connections.items():
        shape = connection.attrib["shape"].split()
        assert shape[0] == edges[start].find("lane").attrib["shape"].split()[-1]
        assert shape[-1] == edges[finish].find("lane").attrib["shape"].split()[0]
        if (start, finish) in turns:
            points = turns[start, finish].findall(
                "./geometry/linkPolyPts/linkPolyPoint"
            )
            source_point = points[len(points) // 2]
            expected = cvt_vissim_to_wgs1984(
                float(source_point.attrib["x"]),
                float(source_point.attrib["y"]),
                *reference,
            )
            centerline = [tuple(map(float, point.split(","))) for point in shape]
            assert any(
                projection(x - offset_x, y - offset_y, inverse=True)
                == pytest.approx(expected, abs=2e-7)
                for x, y in centerline
            )

    link_points = inpx.findall(
        './links/link[@no="1"]/geometry/linkPolyPts/linkPolyPoint'
    )
    for node_end, point in (("begin", link_points[0]), ("end", link_points[-1])):
        node = net.find(f'./junction[@id="1-{node_end}"]')
        assert node is not None
        actual = projection(
            float(node.attrib["x"]) - offset_x,
            float(node.attrib["y"]) - offset_y,
            inverse=True,
        )
        expected = cvt_vissim_to_wgs1984(
            float(point.attrib["x"]), float(point.attrib["y"]), *reference
        )
        assert actual == pytest.approx(expected, abs=2e-7)

    if with_timing:
        logic = net.find('./tlLogic[@programID="cycle"]')
        assert logic is not None
        assert [
            (phase.get("state"), float(phase.get("duration"))) for phase in logic
        ] == [("r", 30), ("g", 25), ("y", 5)]
    else:
        assert "references a missing .sig file" in caplog.text

    demand = ET.parse(routes).getroot()
    source_rates = {"1": 420, "2": 400, "3": 270, "4": 380}
    route_distributions = {
        dist.get("id"): dist for dist in demand.findall("routeDistribution")
    }
    flows = demand.findall("flow")
    assert len(flows) == len(source_rates)
    for flow in flows:
        distribution = route_distributions[flow.get("route")]
        source_link = flow.get("route").split("_", 1)[0]
        assert len(distribution) == 3
        assert float(flow.get("vehsPerHour")) == pytest.approx(
            source_rates[source_link]
        )
        assert sum(
            float(route.get("probability")) for route in distribution
        ) == pytest.approx(1)

    additional = ET.parse(detectors).getroot()
    loop = additional.find('./inductionLoop[@id="1_Entrée"]')
    assert loop is not None
    assert float(loop.get("pos")) == pytest.approx(10, abs=0.1)
    assert additional.find("./entryExitDetector/detEntry") is not None
    assert additional.find("./entryExitDetector/detExit") is not None

    working_dir = tmp_path / "simulation"
    working_dir.mkdir()
    tripinfo = working_dir / "tripinfo.xml"
    geographic_fcd = working_dir / "fcd.xml"
    simulation = subprocess.run(
        [
            "sumo",
            "-c",
            str(sumo_config),
            "--end",
            "90",
            "--no-step-log",
            "--tripinfo-output",
            str(tripinfo),
            "--fcd-output",
            str(geographic_fcd),
            "--fcd-output.geo",
        ],
        cwd=working_dir,
        capture_output=True,
        text=True,
    )
    assert simulation.returncode == 0, simulation.stderr
    assert ET.parse(tripinfo).getroot().find("tripinfo") is not None
    vehicle = ET.parse(geographic_fcd).find("./timestep/vehicle")
    assert vehicle is not None
    min_lon, min_lat, max_lon, max_lat = map(
        float, location.attrib["origBoundary"].split(",")
    )
    assert min_lon - 1e-4 <= float(vehicle.attrib["x"]) <= max_lon + 1e-4
    assert min_lat - 1e-4 <= float(vehicle.attrib["y"]) <= max_lat + 1e-4


@pytest.mark.skipif(
    not (shutil.which("netconvert") and shutil.which("sumo")),
    reason="requires the SUMO binaries",
)
@pytest.mark.parametrize("modern", [False, True], ids=["legacy", "vissim-2026"])
def test_conversion_with_a_connector_as_both_route_endpoints(tmp_path, modern):
    inpx = ET.parse(SAMPLE)
    links = inpx.find("links")
    links.clear()
    for link_id, points, lane_count, attachments in (
        ("11", ((0, 0, 0), (50, 0, 1)), 2, ()),
        ("12", ((50, 10, 1), (140, 10, 1)), 1, ()),
        ("13", ((115, 20, 1), (170, 30, 1)), 1, ()),
        ("31", ((40, 1.6, 0.8), (60, 10, 1)), 1, (("11 2", "40"), ("12 1", "10"))),
        ("32", ((110, 10, 1), (120, 21, 1)), 1, (("12 1", "60"), ("13 1", "5"))),
    ):
        link = ET.SubElement(links, "link", no=link_id, name=f"Link {link_id}")
        if attachments:
            (from_lane, from_pos), (to_lane, to_pos) = attachments
            from_ref = {"link": from_lane.split()[0]} if modern else {"lane": from_lane}
            ET.SubElement(link, "fromLinkEndPt", attrib=from_ref, pos=from_pos)
        polyline = ET.SubElement(ET.SubElement(link, "geometry"), "linkPolyPts")
        for x, y, z in points:
            ET.SubElement(polyline, "linkPolyPoint", x=str(x), y=str(y), zOffset=str(z))
        lanes = ET.SubElement(link, "lanes")
        for _ in range(lane_count):
            lane = ET.SubElement(lanes, "lane", width="3.2")
            if attachments and modern:
                ET.SubElement(
                    ET.SubElement(lane, "fromLanes"), "objectRef", key=from_lane
                )
                ET.SubElement(ET.SubElement(lane, "toLanes"), "objectRef", key=to_lane)
        if modern and link_id == "31":
            added_lane = ET.SubElement(lanes, "lane", width="3.2")
            ET.SubElement(
                ET.SubElement(added_lane, "toLanes"), "objectRef", key=to_lane
            )
        if attachments:
            to_ref = {"link": to_lane.split()[0]} if modern else {"lane": to_lane}
            ET.SubElement(link, "toLinkEndPt", attrib=to_ref, pos=to_pos)
    if modern:
        speeds = inpx.find("desSpeedDistributions")
        speeds.tag = "speedDistributions"
        for distribution in speeds:
            distribution.tag = "speedDistribution"

    inpx.find("conflictAreas").clear()
    inpx.find("simulation").set("simPeriod", "90")
    heads = inpx.find("signalHeads")
    heads.clear()
    ET.SubElement(heads, "signalHead", no="1", lane="31 1", pos="9", sg="1 1")
    (tmp_path / "xl_0021.sig").write_text(SIGNAL_PROGRAM, encoding="utf-8")

    inputs = inpx.find("vehicleInputs")
    inputs.clear()
    source_input = ET.SubElement(inputs, "vehicleInput", no="1", link="31")
    ET.SubElement(
        ET.SubElement(source_input, "timeIntVehVols"),
        "timeIntervalVehVolume",
        timeInt="1 0",
        vehComp="1",
        volume="60",
        volType="EXACT",
    )
    decisions = inpx.find("vehicleRoutingDecisionsStatic")
    decisions.clear()
    decision = ET.SubElement(
        decisions, "vehicleRoutingDecisionStatic", no="1", link="31", pos="5.25"
    )
    route = ET.SubElement(
        ET.SubElement(decision, "vehRoutSta"),
        "vehicleRouteStatic",
        no="1",
        destLink="32",
        destPos="6.75",
        relFlow="",
    )
    ET.SubElement(ET.SubElement(route, "linkSeq"), "intObjectRef", key="12")
    source = tmp_path / (
        "connector endpoints, modern.inpx" if modern else "connector endpoints.inpx"
    )
    inpx.write(source, encoding="utf-8", xml_declaration=True)

    network = Path(VISSIM2SUMO(source).vissim_to_sumo())
    if modern:
        assert network.name == "connector endpoints_ modern.net.xml"
    net = ET.parse(network)
    demand = ET.parse(network.with_suffix("").with_suffix(".rou.xml"))
    route = demand.find("./route[@id='vissim_1_1']").attrib["edges"].split()
    assert [base for base, _ in groupby(edge.split("[")[0] for edge in route)] == [
        "31",
        "12",
        "32",
    ]
    assert (
        net.find(f"./edge[@id='{route[0]}']/param[@key='vissim.startPos']").get("value")
        == "5.25"
    )
    assert (
        net.find(f"./edge[@id='{route[-1]}']/param[@key='vissim.endPos']").get("value")
        == "6.75"
    )
    assert net.find("./tlLogic[@programID='cycle']") is not None
    assert any(
        connection.get("from").split("[", 1)[0] == "11"
        and connection.get("to").split("[", 1)[0] == "31"
        and connection.get("fromLane") == "1"
        and connection.get("toLane") == "0"
        for connection in net.findall("connection")
    )
    if modern:
        assert not any(
            connection.get("from").split("[", 1)[0] == "11"
            and connection.get("to").split("[", 1)[0] == "31"
            and connection.get("toLane") == "1"
            for connection in net.findall("connection")
        )
        assert any(
            connection.get("from").split("[", 1)[0] == "31"
            and connection.get("to").split("[", 1)[0] == "12"
            and connection.get("fromLane") == "1"
            and connection.get("toLane") == "0"
            for connection in net.findall("connection")
        )
    lane_coords = net.find(f"./edge[@id='{route[0]}']/lane").attrib["shape"].split()
    assert float(lane_coords[-1].split(",")[2]) > float(lane_coords[0].split(",")[2])

    tripinfo = tmp_path / "trips.xml"
    simulation = subprocess.run(
        [
            "sumo",
            "-c",
            str(network.with_suffix("").with_suffix(".sumocfg")),
            "--no-step-log",
            "--tripinfo-output",
            str(tripinfo),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert simulation.returncode == 0, simulation.stderr
    trip = ET.parse(tripinfo).find("tripinfo")
    assert trip is not None
    assert trip.get("departLane").rsplit("_", 1)[0] == route[0]
    assert float(trip.get("departPos")) == 0
    assert trip.get("arrivalLane").rsplit("_", 1)[0] == route[-1]


@pytest.mark.skipif(
    not (shutil.which("netconvert") and shutil.which("sumo")), reason="requires SUMO"
)
def test_unambiguous_vehicle_input_exports_demand(tmp_path):
    inpx = ET.parse(SAMPLE)
    links = inpx.find("links")
    for link in list(links):
        if link.get("no") != "4":
            links.remove(link)
    for tag in (
        "vehicleRoutingDecisionsStatic",
        "signalControllers",
        "signalHeads",
        "conflictAreas",
    ):
        inpx.find(tag).clear()
    inputs = inpx.find("vehicleInputs")
    for entry in list(inputs):
        if entry.get("link") != "4":
            inputs.remove(entry)
    source = tmp_path / "single link.inpx"
    inpx.write(source, encoding="utf-8", xml_declaration=True)

    assert VISSIM2SUMO(source).vissim_to_sumo()
    demand = ET.parse(tmp_path / "single link.rou.xml")
    assert demand.find("./routeDistribution/route").get("edges") == "4"
    assert float(demand.find("flow").get("vehsPerHour")) == 380


@pytest.mark.skipif(
    not (shutil.which("netconvert") and shutil.which("sumo")), reason="requires SUMO"
)
def test_reference_network_preserves_layout_and_maps_routes(tmp_path):
    reference = Path(
        VISSIM2SUMO(SAMPLE, output_dir=tmp_path / "reference").vissim_to_sumo()
    )
    exported = Path(
        VISSIM2SUMO(
            SAMPLE, output_dir=tmp_path / "matched", reference_network=reference
        ).vissim_to_sumo()
    )
    assert exported.read_bytes() == reference.read_bytes()
    demand = ET.parse(exported.with_suffix("").with_suffix(".rou.xml"))
    assert len(demand.findall("route")) == 12
    assert len(demand.findall("flow")) == 4
    result = subprocess.run(
        [
            "sumo",
            "-c",
            str(exported.with_suffix("").with_suffix(".sumocfg")),
            "--end",
            "30",
            "--route-steps",
            "0",
            "--no-step-log",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not shutil.which("netconvert"), reason="requires SUMO tools")
def test_reference_routes_trim_an_approach_at_the_network_boundary(tmp_path, caplog):
    inpx = ET.parse(SAMPLE)
    for tag in ("refPointMap", "refPointNet"):
        inpx.find(f"./netPara/{tag}").attrib.update(x="0", y="0")
    links = inpx.find("links")
    links.clear()
    link = ET.SubElement(links, "link", no="4")
    points = ET.SubElement(ET.SubElement(link, "geometry"), "linkPolyPts")
    ET.SubElement(points, "linkPolyPoint", x="-35", y="0")
    ET.SubElement(points, "linkPolyPoint", x="100", y="0")
    ET.SubElement(ET.SubElement(link, "lanes"), "lane", width="3.2")
    decisions = inpx.find("vehicleRoutingDecisionsStatic")
    decisions.clear()
    decision = ET.SubElement(
        decisions, "vehicleRoutingDecisionStatic", no="1", link="4", pos="0"
    )
    ET.SubElement(
        ET.SubElement(decision, "vehRoutSta"),
        "vehicleRouteStatic",
        no="1",
        destLink="4",
        destPos="135",
    )
    source = tmp_path / "extended.inpx"
    inpx.write(source, encoding="utf-8", xml_declaration=True)
    reference = tmp_path / "reference.net.xml"
    reference.write_text(
        """<net version="1.20">
            <location netOffset="0,0" origBoundary="0,0,100,0" convBoundary="0,0,100,0" projParameter="!"/>
            <edge id="main" from="a" to="b">
                <lane id="main_0" index="0" speed="13.9" length="100" shape="0,0 100,0"/>
            </edge>
            <junction id="a" type="dead_end" x="0" y="0" incLanes="" intLanes=""/>
            <junction id="b" type="dead_end" x="100" y="0" incLanes="main_0" intLanes=""/>
        </net>""",
        encoding="utf-8",
    )

    assert VISSIM2SUMO(source, reference_network=reference).vissim_to_sumo()
    demand = ET.parse(tmp_path / "extended.rou.xml")
    assert demand.find("./route[@id='vissim_1_1']").get("edges") == "main"
    assert "Trimmed 1 Vissim routes at the SUMO reference boundary" in caplog.text


@pytest.mark.skipif(
    not AVEIRO.is_file() or not (shutil.which("netconvert") and shutil.which("sumo")),
    reason="requires the Aveiro dataset and SUMO binaries",
)
def test_aveiro_restores_all_source_links_lanes_and_static_routes(tmp_path, caplog):
    network = Path(VISSIM2SUMO(AVEIRO, output_dir=tmp_path).vissim_to_sumo())
    net = ET.parse(network)
    demand = ET.parse(tmp_path / f"{AVEIRO.stem}.rou.xml")
    original = ET.parse(AVEIRO)

    def base(edge):
        return edge.split("[", 1)[0]

    edges = {
        edge.attrib["id"]: edge
        for edge in net.findall("edge")
        if not edge.get("function")
    }
    assert set(map(base, edges)) == {
        link.get("no") for link in original.findall("./links/link")
    }
    lane_movements = defaultdict(set)
    connections = set()
    for movement in net.findall("connection"):
        origin, target = movement.get("from"), movement.get("to")
        if origin in edges and target in edges:
            lane_movements[base(origin), base(target)].add(
                (int(movement.attrib["fromLane"]), int(movement.attrib["toLane"]))
            )
            connections.add((origin, target))
    connectors = original.findall("./links/link[fromLinkEndPt]")
    assert len(connectors) == 1346
    for connector in connectors:
        connector_id = connector.attrib["no"]
        start, from_lane = connector.find("fromLinkEndPt").attrib["lane"].split()
        end, to_lane = connector.find("toLinkEndPt").attrib["lane"].split()
        for lane, _ in enumerate(connector.findall("./lanes/lane")):
            assert (int(from_lane) - 1 + lane, lane) in lane_movements[
                start, connector_id
            ]
            assert (lane, int(to_lane) - 1 + lane) in lane_movements[connector_id, end]

    mapped_routes = {
        route.attrib["id"]: route.attrib["edges"].split()
        for route in demand.findall("route")
    }
    assert len(mapped_routes) == 179
    for decision in original.findall(
        "./vehicleRoutingDecisionsStatic/vehicleRoutingDecisionStatic"
    ):
        for route in decision.findall(".//vehicleRouteStatic"):
            path = mapped_routes[f"vissim_{decision.attrib['no']}_{route.attrib['no']}"]
            source_sequence = [
                decision.get("link"),
                *(ref.get("key") for ref in route.findall(".//intObjectRef")),
                route.get("destLink"),
            ]
            assert [link for link, _ in groupby(map(base, path))] == [
                link for link, _ in groupby(source_sequence)
            ]
            assert all(pair in connections for pair in zip(path, path[1:]))
    assert "Its links are disconnected" not in caplog.text

    summary = tmp_path / "summary.xml"
    simulation = subprocess.run(
        [
            "sumo",
            "-c",
            str(tmp_path / f"{AVEIRO.stem}.sumocfg"),
            "--no-step-log",
            "--summary-output",
            str(summary),
            "--seed",
            "42",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert simulation.returncode == 0, simulation.stderr
    last_step = ET.parse(summary).getroot()[-1]
    assert float(last_step.get("time")) == 7199
    assert int(last_step.get("arrived")) > 0
    assert int(last_step.get("collisions")) == int(last_step.get("teleports")) == 0
