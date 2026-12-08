import json
from pathlib import Path

import pandas as pd
import pytest
from pyproj import CRS
from shapely import wkt

from vissim2gmns import vissim_gmns


DATASETS = Path(__file__).resolve().parents[1] / "datasets"


@pytest.mark.parametrize(
    "filename, geographic",
    [
        ("one_intersection/xl_002_001.inpx", True),
        ("multilane_connect/vissim.inpx", False),
    ],
)
def test_exports_gmns_tables_with_matching_nodes_and_lanes(
    tmp_path, filename, geographic
):
    output = tmp_path / "gmns"
    tables = vissim_gmns(DATASETS / filename, output)

    expected_files = {
        "node.csv",
        "link.csv",
        "lane.csv",
        "movement.csv",
        "config.csv",
        "signal_controller.csv",
        "signal_timing_plan.csv",
        "signal_timing_phase.csv",
        "signal_phase_mvmt.csv",
        "signal_coordination.csv",
        "signal_detector.csv",
        "location.csv",
    }
    if filename == "multilane_connect/vissim.inpx":
        expected_files.add("segment.csv")
    assert {path.name for path in output.iterdir()} == expected_files
    config = pd.read_csv(output / "config.csv").iloc[0]
    assert (config.short_length, config.long_length) == ("m", "km")
    assert CRS.from_user_input(config.crs).is_geographic == geographic

    nodes = tables["node"].set_index("node_id")
    links = tables["link"].set_index("link_id")
    lanes = tables["lane"].set_index("lane_id")
    movements = tables["movement"].set_index("mvmt_id")
    assert all(table.index.is_unique for table in (nodes, links, lanes, movements))
    assert links.directed.all()
    assert (links.length > 0).all()
    assert set(lanes.link_id) == set(links.index)
    assert lanes.groupby("link_id").size().to_dict() == links.lanes.to_dict()
    assert movements[["end_ib_lane", "end_ob_lane"]].isna().all().all()

    for link in links.itertuples():
        coordinates = wkt.loads(link.geometry).coords
        assert coordinates[0] == pytest.approx(
            nodes.loc[link.from_node_id, ["x_coord", "y_coord"]]
        )
        assert coordinates[-1] == pytest.approx(
            nodes.loc[link.to_node_id, ["x_coord", "y_coord"]]
        )

    lane_keys = set(zip(lanes.link_id, lanes.lane_num))
    for movement in movements.itertuples():
        assert links.at[movement.ib_link_id, "to_node_id"] == movement.node_id
        assert links.at[movement.ob_link_id, "from_node_id"] == movement.node_id
        assert (movement.ib_link_id, movement.start_ib_lane) in lane_keys
        assert (movement.ob_link_id, movement.start_ob_lane) in lane_keys

    if filename == "multilane_connect/vissim.inpx":
        # Legacy connector 10008 starts at Vissim lane 2 and spans two lanes.
        connector_sections = links.index[links.vissim_link_id == "10008"]
        entries = movements[
            movements.ob_link_id.isin(connector_sections)
            & ~movements.ib_link_id.isin(connector_sections)
        ]
        assert set(zip(entries.start_ib_lane, entries.start_ob_lane)) == {
            (2, 2),
            (1, 1),
        }
        assert set(links.loc[entries.ib_link_id, "vissim_link_id"]) == {"3"}


@pytest.fixture
def modern_source(tmp_path):
    source = tmp_path / "modern.inpx"
    source.write_text(
        """\
<network><links>
  <link no="1" name="Approach" gradient="2.5">
    <geometry><linkPolyPts><linkPolyPoint x="0" y="0"/><linkPolyPoint x="100" y="0"/></linkPolyPts></geometry>
    <lanes><lane width="3.1" markingType="7"/><lane width="3.5"/><lane width="3.8"/></lanes>
  </link>
  <link no="2">
    <geometry><linkPolyPts><linkPolyPoint x="40" y="20"/><linkPolyPoint x="140" y="20"/></linkPolyPts></geometry>
    <lanes><lane/><lane/><lane/></lanes>
  </link>
  <link no="10">
    <fromLinkEndPt link="1" pos="40"/>
    <geometry><linkPolyPts><linkPolyPoint x="40" y="0"/><linkPolyPoint x="40" y="20"/></linkPolyPts></geometry>
    <lanes>
      <lane>
        <fromLanes><objectRef key="1 1"/><objectRef key="1 3"/></fromLanes>
        <toLanes><objectRef key="2 2"/></toLanes>
      </lane>
      <lane><toLanes><objectRef key="2 3"/></toLanes></lane>
    </lanes>
    <toLinkEndPt link="2" pos="0"/>
  </link>
  <link no="20">
    <fromLinkEndPt link="10" pos="5"/>
    <geometry><linkPolyPts><linkPolyPoint x="40" y="5"/><linkPolyPoint x="60" y="20"/></linkPolyPts></geometry>
    <lanes><lane>
      <fromLanes><objectRef key="10 2"/></fromLanes>
      <toLanes><objectRef key="2 1"/></toLanes>
    </lane></lanes>
    <toLinkEndPt link="2" pos="20"/>
  </link>
</links></network>
""",
        encoding="utf-8",
    )
    return source


def test_splits_at_attachments_and_preserves_explicit_lane_pairs(modern_source):
    tables = vissim_gmns(modern_source)
    links = tables["link"].set_index("link_id")
    lanes = tables["lane"].set_index("lane_id")
    assert links.loc[["1[0]", "1[1]"], "length"].tolist() == pytest.approx([0.04, 0.06])
    assert links.loc[["10[0]", "10[1]"], "length"].tolist() == pytest.approx(
        [0.005, 0.015]
    )
    assert wkt.loads(links.at["1[0]", "geometry"]).coords[-1] == (40, 0)
    assert lanes.loc[["1[0]_3", "1[0]_2", "1[0]_1"], "lane_num"].tolist() == [1, 2, 3]
    assert lanes.loc[["1[0]_3", "1[0]_2", "1[0]_1"], "width"].tolist() == [
        3.8,
        3.5,
        3.1,
    ]

    turns = tables["movement"].groupby(["ib_link_id", "ob_link_id"])
    actual_pairs = {
        link_pair: set(zip(rows.start_ib_lane, rows.start_ob_lane))
        for link_pair, rows in turns
    }
    assert actual_pairs == {
        ("1[0]", "1[1]"): {(1, 1), (2, 2), (3, 3)},
        ("2[0]", "2[1]"): {(1, 1), (2, 2), (3, 3)},
        ("10[0]", "10[1]"): {(1, 1), (2, 2)},
        ("1[0]", "10[0]"): {(3, 2), (1, 2)},
        ("10[1]", "2[0]"): {(2, 2), (1, 1)},
        ("10[0]", "20"): {(1, 1)},
        ("20", "2[1]"): {(1, 3)},
    }


def test_inc_fields_appends_source_fields_after_gmns_columns(modern_source, tmp_path):
    standard = vissim_gmns(modern_source, output_dir="")
    assert not (tmp_path / "gmns_output").exists()
    output = tmp_path / "extended"
    tables = vissim_gmns(modern_source, output_dir=output, inc_fields=True)

    assert "@gradient" not in standard["link"].columns
    assert "lane_index" not in standard["lane"].columns
    for name, table in standard.items():
        assert list(tables[name].columns[: len(table.columns)]) == list(table.columns)
        pd.testing.assert_frame_equal(tables[name][table.columns], table)
    assert {"10", "20"} == set(tables["movement"].vissim_connector_id.dropna())
    assert tables["node"].vissim_link_pos_m.notna().all()

    links = pd.read_csv(output / "link.csv", dtype=str).set_index("link_id")
    assert links.loc[["1[0]", "1[1]"], "@no"].tolist() == ["1", "1"]
    assert links.loc[["1[0]", "1[1]"], "@gradient"].tolist() == ["2.5", "2.5"]
    assert links.loc[["1[0]", "1[1]"], "grade"].tolist() == ["2.5", "2.5"]
    assert links.at["1[0]", "name"] == links.at["1[0]", "@name"] == "Approach"
    assert (
        json.loads(links.at["1[0]", "inpx_geometry"])["linkPolyPts"]["linkPolyPoint"][
            1
        ]["@x"]
        == "100"
    )
    assert json.loads(links.at["10[0]", "fromLinkEndPt"]) == {
        "@link": "1",
        "@pos": "40",
    }
    assert wkt.loads(links.at["1[0]", "geom"]).bounds[2] == pytest.approx(100)

    lanes = pd.read_csv(output / "lane.csv", dtype=str).set_index("lane_id")
    assert lanes.loc[["1[0]_1", "1[1]_1"], "@markingType"].tolist() == ["7", "7"]
    assert (lanes.at["1[0]_1", "lane_index"], lanes.at["1[0]_1", "lane_num"]) == (
        "1",
        "3",
    )
    assert json.loads(lanes.at["10[0]_1", "fromLanes"]) == {
        "objectRef": [{"@key": "1 1"}, {"@key": "1 3"}],
    }
    source_lane_geom = wkt.loads(lanes.at["1[0]_1", "geom"])
    assert source_lane_geom.length == pytest.approx(100)
    assert source_lane_geom.coords[0][1] < 0


def test_uses_available_inpx_attributes_and_locates_objects_on_split_links(tmp_path):
    source = tmp_path / "attributes.inpx"
    source.write_text(
        """\
<network vissimVersion="2026">
  <netPara linkGradBas="ZCOORDINATES" unitSpeed="MILESPERHOUR"/>
  <levels><level no="1" zCoord="10"/></levels>
  <userDefinedAttributes>
    <userDefinedAttribute no="11" objType="LINK" nameShort="Cap" nameLong="Capacity"/>
    <userDefinedAttribute no="12" objType="LINK" nameShort="FacilityType"/>
    <userDefinedAttribute no="13" objType="LINK" nameShort="Toll"/>
  </userDefinedAttributes>
  <links>
    <link no="1" level="1" gradient="-5" mesoSpeedModel="VEHICLEBASED" mesoSpeed="50">
      <geometry><linkPolyPts><linkPolyPoint x="0" y="0" zOffset="0"/>
        <linkPolyPoint x="100" y="0" zOffset="10"/></linkPolyPts></geometry>
      <lanes>
        <lane width="3.2"><noLnChL allVehTypes="true"/>
          <blockedVehClasses><intObjectRef key="20"/></blockedVehClasses></lane>
        <lane width="3.5"><noLnChR allVehTypes="true"/></lane>
      </lanes>
      <uda key="11" value="1700"/><uda key="12" value="arterial"/><uda key="13" value="1.5"/>
    </link>
    <link no="2" mesoSpeedModel="LINKBASED" mesoSpeed="45">
      <geometry><points3D><point3D x="0" y="20"/><point3D x="50" y="20"/></points3D></geometry>
      <lanes><lane/></lanes><uda key="11" value="-200"/>
    </link>
  </links>
  <nodes>
    <node no="5" name="Checkpoint" anmZoneNo="42" nodeType="checkpoint">
      <linkSegs><linkSegment link="1" fromPos="39" internalToPos="41"/></linkSegs>
    </node>
    <node no="6" name="West end"><geometry><points><point x="-1" y="-1"/><point x="1" y="-1"/>
      <point x="1" y="1"/><point x="-1" y="1"/></points></geometry></node>
  </nodes>
  <zones><zone no="42" name="Downtown"/></zones>
  <stopSigns><stopSign no="7" lane="1 1" pos="40" name="Stop here"/></stopSigns>
  <priorityRules><priorityRule no="8" lane="2 1" pos="35" allVehTypes="true">
    <conflictMarkers><conflictMarker lane="1 1" pos="50" minGapTime="2"/></conflictMarkers>
  </priorityRule></priorityRules>
  <ptStops><ptStop no="7" lane="1 2" pos="45" length="4"/>
    <ptStop no="8" lane="1 5" pos="55"/>
  </ptStops>
  <parkingLots><parkingLot no="7" lane="1 1" pos="60" zone="42" capacity="8"/></parkingLots>
  <dataCollectionPoints><dataCollectionPoint no="7" lane="2 1" pos="10"/></dataCollectionPoints>
  <detectors><detector no="7" lane="1 1" pos="30" length="2" customField="detector"/></detectors>
  <vehicleTravelTimeMeasurements><vehicleTravelTimeMeasurement no="5">
    <start link="1" pos="15"/><end link="2" pos="25"/>
  </vehicleTravelTimeMeasurement></vehicleTravelTimeMeasurements>
  <vehicleTypes>
    <vehicleType no="100" name="Car" pce="1" personsPerVehicle="1.2"/>
    <vehicleType no="200" name="Truck" pce="2" persons_per_vehicle="1"/>
  </vehicleTypes>
  <vehicleClasses><vehicleClass no="20" name="Trucks">
    <vehTypes><intObjectRef key="200"/></vehTypes>
  </vehicleClass></vehicleClasses>
</network>
""",
        encoding="utf-8",
    )

    standard = vissim_gmns(source, output_dir="")
    tables = vissim_gmns(source, inc_fields=True)
    for name, table in standard.items():
        pd.testing.assert_frame_equal(tables[name][table.columns], table)

    links = tables["link"].set_index("link_id")
    assert links.loc[["1[0]", "1[1]"], "grade"].tolist() == pytest.approx([10, 10])
    assert links.loc[["1[0]", "1[1]"], "capacity"].tolist() == [1700, 1700]
    assert links.at["1[0]", "facility_type"] == "arterial"
    assert links.at["1[0]", "toll"] == pytest.approx(1.5)
    assert pd.isna(links.at["1[0]", "free_speed"])
    assert links.loc[["2[0]", "2[1]"], "capacity"].isna().all()
    assert links.loc[["2[0]", "2[1]"], "free_speed"].tolist() == [45, 45]
    assert tables["config"].at[0, "speed"] == "km/h"
    assert tables["config"].at[0, "@vissimVersion"] == "2026"

    lanes = tables["lane"].set_index("lane_id")
    assert lanes.at["1[0]_1", "l_barrier"] == "regulatory"
    assert lanes.at["1[0]_2", "r_barrier"] == "regulatory"
    assert lanes.at["1[1]_1", "allowed_uses"] == "vissim_type_100"
    assert tables["use_group"].at[0, "uses"] == "vissim_type_200"
    assert tables["use_definition"].pce.tolist() == [1, 2]

    movements = tables["movement"]
    (controlled,) = list(movements.loc[movements.ctrl_type == "stop"].itertuples())
    assert (controlled.ib_link_id, controlled.start_ib_lane, controlled.type) == (
        "1[0]",
        2,
        "thru",
    )
    assert json.loads(controlled.vissim_controls)[0]["@no"] == "7"
    (yielding,) = list(movements.loc[movements.ctrl_type == "yield"].itertuples())
    assert (yielding.ib_link_id, yielding.start_ib_lane) == ("2[0]", 1)
    node = tables["node"].set_index("node_id").loc[controlled.node_id]
    assert (node["name"], node.node_type, node.ctrl_type, node.zone_id) == (
        "Checkpoint",
        "checkpoint",
        "stop",
        "42",
    )
    assert node.z_coord == pytest.approx(14)
    assert (
        tables["node"].set_index("node_id").at[links.at["1[0]", "from_node_id"], "name"]
        == "West end"
    )

    locations = tables["location"].set_index("loc_id")
    assert set(locations.index) == {
        "7",
        "stop_sign:7",
        "parking:7",
        "public_transport_stop:7",
        "data_collection_point:7",
        "priority_rule:8",
        "travel_time_start:5",
        "travel_time_end:5",
    }
    parking = locations.loc["parking:7"]
    assert (parking.link_id, parking.ref_node_id, parking.lr, parking.zone_id) == (
        "1[1]",
        controlled.node_id,
        20,
        "42",
    )
    assert parking["@capacity"] == "8"
    assert locations.at["7", "@customField"] == "detector"
    assert tables["zone"].at[0, "name"] == "Downtown"
    location_file = tmp_path / "gmns_output" / "location.csv"
    assert pd.read_csv(location_file, dtype=str).loc[0, "@customField"] == "detector"


def test_uniform_speed_controls_populate_link_and_segment_speeds(tmp_path):
    source = tmp_path / "speeds.inpx"
    decisions = "".join(
        f'<desSpeedDecision no="{i}" lane="1 {i}" pos="0" timeTo="3600">'
        '<vehClassDesSpeedDistr><vehClassDesSpeedDistribution vehClass="10" desSpeedDistr="1"/>'
        "</vehClassDesSpeedDistr></desSpeedDecision>"
        for i in (1, 2)
    )
    areas = "".join(
        f'<reducedSpeedArea no="{i}" lane="1 {lane}" pos="{position}" length="20" timeTo="{time_to}">'
        '<vehClassSpeedRed><vehClassSpeedReduction vehClass="10" desSpeedDistr="2"/>'
        "</vehClassSpeedRed></reducedSpeedArea>"
        for i, lane, position, time_to in (
            (1, 1, 20, 3600),
            (2, 2, 20, 3600),
            (3, 1, 5, 1800),
        )
    )
    source.write_text(
        f"""\
<network>
 <simulation simPeriod="3600"/>
 <links><link no="1"><geometry><linkPolyPts><linkPolyPoint x="0" y="0"/>
   <linkPolyPoint x="100" y="0"/></linkPolyPts></geometry><lanes><lane/><lane/></lanes></link></links>
 <stopSigns><stopSign no="1" lane="1 2" pos="50"/></stopSigns>
 <vehicleTypes><vehicleType no="100"/></vehicleTypes>
 <vehicleClasses><vehicleClass no="10"><vehTypes><intObjectRef key="100"/></vehTypes>
 </vehicleClass></vehicleClasses>
 <desSpeedDistributions>
  <desSpeedDistribution no="1"><speedDistrDatPts><speedDistributionDataPoint x="30" fx="0"/>
    <speedDistributionDataPoint x="50" fx="1"/></speedDistrDatPts></desSpeedDistribution>
  <desSpeedDistribution no="2"><speedDistrDatPts><speedDistributionDataPoint x="20" fx="1"/>
    </speedDistrDatPts></desSpeedDistribution>
 </desSpeedDistributions>
 <desSpeedDecisions>{decisions}</desSpeedDecisions>
 <reducedSpeedAreas>{areas}</reducedSpeedAreas>
</network>
""",
        encoding="utf-8",
    )

    tables = vissim_gmns(source, output_dir="", inc_fields=True)
    links = tables["link"].set_index("link_id")
    assert links.at["1[1]", "free_speed"] == 40
    assert pd.isna(links.at["1[0]", "free_speed"])
    segment = tables["segment"]
    assert list(
        segment[["start_lr", "end_lr", "free_speed"]].itertuples(index=False, name=None)
    ) == [
        (0, 5, 40),
        (25, 40, 20),
        (40, 50, 40),
    ]
    assert segment.ref_node_id.eq(links.at["1[0]", "from_node_id"]).all()
    assert json.loads(segment.at[1, "vissim_speed_locations"]) == [
        "reduced_speed_area:1",
        "reduced_speed_area:2",
    ]
    assert "reduced_speed_area:3" in set(tables["location"].loc_id)
    assert "use_definition" not in tables


@pytest.mark.parametrize(
    "original, replacement, error",
    [
        ('key="1 3"', 'key="1 4"', "Invalid lane references on link 1"),
        ('link="1" pos="40"', 'link="1" pos="101"', "outside link 1"),
    ],
)
def test_invalid_attachments_leave_no_output(
    modern_source, original, replacement, error
):
    source_text = modern_source.read_text(encoding="utf-8")
    modern_source.write_text(
        source_text.replace(original, replacement), encoding="utf-8"
    )
    output = modern_source.parent / "gmns"

    with pytest.raises(ValueError, match=error):
        vissim_gmns(modern_source, output)

    assert not output.exists()


def test_connector_at_origin_and_destination_ends_keeps_both_movements(modern_source):
    source_text = modern_source.read_text(encoding="utf-8")
    source_text = source_text.replace('link="1" pos="40"', 'link="1" pos="0"')
    source_text = source_text.replace('link="2" pos="20"', 'link="2" pos="100"')
    modern_source.write_text(source_text, encoding="utf-8")

    tables = vissim_gmns(modern_source)
    links = tables["link"].set_index("link_id")
    assert links.loc[["1[0]", "2[1]"], "length"].tolist() == pytest.approx([1e-6, 1e-6])
    movements = tables["movement"]
    assert ("1[0]", "10[0]") in set(zip(movements.ib_link_id, movements.ob_link_id))
    assert ("20", "2[1]") in set(zip(movements.ib_link_id, movements.ob_link_id))


def test_default_output_uses_gmns_subfolder_of_the_input_directory(
    modern_source, tmp_path, monkeypatch
):
    working_directory = tmp_path / "working"
    working_directory.mkdir()
    monkeypatch.chdir(working_directory)

    tables = vissim_gmns(Path("..") / modern_source.name)

    destination = modern_source.parent / "gmns_output"
    assert {path.name for path in destination.glob("*.csv")} == {
        f"{name}.csv" for name in tables
    }
    assert not list(modern_source.parent.glob("*.csv"))
    assert not (working_directory / "gmns_output").exists()


def test_single_link_exports_empty_movement_table_and_preserves_existing_csv(tmp_path):
    source = tmp_path / "single.inpx"
    source.write_text(
        """\
<network><links><link no="7">
  <geometry><linkPolyPts><linkPolyPoint x="0" y="0"/><linkPolyPoint x="25" y="0"/></linkPolyPts></geometry>
  <lanes><lane/></lanes>
</link></links></network>
""",
        encoding="utf-8",
    )
    output = tmp_path / "gmns"
    output.mkdir()
    existing = output / "lane.csv"
    existing.write_text("previous export\n", encoding="utf-8")

    with pytest.raises(FileExistsError):
        vissim_gmns(source, output)
    assert existing.read_text(encoding="utf-8") == "previous export\n"
    assert list(output.iterdir()) == [existing]

    tables = vissim_gmns(source, tmp_path / "fresh")
    assert set(tables) == {"node", "link", "lane", "movement", "config"}
    assert tables["link"].link_id.tolist() == ["7"]
    assert tables["lane"].lane_num.tolist() == [1]
    movements = pd.read_csv(tmp_path / "fresh" / "movement.csv")
    assert movements.empty
    assert {"mvmt_id", "node_id", "ib_link_id", "ob_link_id"} <= set(movements)


@pytest.mark.parametrize("inc_fields", [False, True])
def test_pedestrian_area_uses_combined_width_without_traffic_lanes(
    tmp_path, inc_fields
):
    source = tmp_path / "pedestrian.inpx"
    width_strips = '<lane width="0.6"/>' * 83
    source.write_text(
        f"""\
<network><links><link no="1" isPedArea="true">
  <geometry><linkPolyPts><linkPolyPoint x="0" y="0"/><linkPolyPoint x="40" y="0"/></linkPolyPts></geometry>
  <lanes>{width_strips}</lanes>
</link></links></network>
""",
        encoding="utf-8",
    )

    tables = vissim_gmns(source, inc_fields=inc_fields)
    link = tables["link"].iloc[0]
    assert link.facility_type == "pedestrian_area"
    assert link.row_width == pytest.approx(49.8)
    assert link.lanes == 0
    assert tables["lane"].empty
    assert tables["movement"].empty
    if inc_fields:
        assert link.num_lanes == 83
        assert {"lane_index", "geom"} <= set(tables["lane"].columns)
