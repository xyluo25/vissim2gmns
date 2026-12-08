import json
from base64 import b64encode
from csv import DictReader

import pandas as pd
import pytest

from vissim2gmns import vissim_gmns


FIXED_TIME_PROGRAMS = """\
<sc id="7">
  <signaldisplays>
    <display id="1" state="RED"/><display id="2" state="REDAMBER"/>
    <display id="3" state="GREEN"/><display id="4" state="AMBER"/>
  </signaldisplays>
  <signalsequences><signalsequence id="3">
    <state display="1" isFixedDuration="false"/>
    <state display="2" isFixedDuration="true" defaultDuration="1000"/>
    <state display="3" isFixedDuration="false"/>
    <state display="4" isFixedDuration="true" defaultDuration="3000"/>
  </signalsequence></signalsequences>
  <progs>
    <prog id="1" cycletime="65000" offset="0"><sgs><sg sg_id="2" signal_sequence="3">
      <cmds><cmd display="3" begin="0"/><cmd display="1" begin="20000"/></cmds>
    </sg></sgs></prog>
    <prog id="2" cycletime="60000" offset="1500"><sgs><sg sg_id="2" signal_sequence="3">
      <cmds><cmd display="3" begin="55000"/><cmd display="1" begin="15000"/></cmds>
    </sg></sgs></prog>
  </progs>
  <dailyProgLists><dailyProgList id="1000"><dailyProgListItems>
    <dailyProgListItem time="0" prog_id="1"/>
    <dailyProgListItem time="600000" prog_id="2"/>
  </dailyProgListItems></dailyProgList></dailyProgLists>
</sc>
"""


def _network(tmp_path, controllers, heads=None, detectors=""):
    source = tmp_path / "signal network.inpx"
    if heads is None:
        heads = '<signalHead no="1" lane="1 1" pos="40" sg="7 2"/>'
    source.write_text(
        f"""\
<network>
  <links>
    <link no="1">
      <geometry><linkPolyPts><linkPolyPoint x="0" y="0"/><linkPolyPoint x="100" y="0"/></linkPolyPts></geometry>
      <lanes><lane width="3.5"/><lane width="3.2"/></lanes>
    </link>
    <link no="2" isPedArea="true">
      <geometry><linkPolyPts><linkPolyPoint x="20" y="0"/><linkPolyPoint x="20" y="30"/></linkPolyPts></geometry>
      <lanes><lane width="3"/></lanes>
    </link>
  </links>
  <signalControllers>{controllers}</signalControllers>
  <signalHeads>{heads}</signalHeads>
  <detectors>{detectors}</detectors>
</network>
""",
        encoding="utf-8",
    )
    return source


@pytest.mark.parametrize("inc_fields", [False, True])
def test_simple_timing_exports_vehicle_and_pedestrian_bindings_and_detector(
    tmp_path, inc_fields
):
    source = _network(
        tmp_path,
        """\
<signalController no="7" type="FIXEDTIMESIMPLE" cycTm="60" offset="5">
  <sgs>
    <signalGroup no="2" endRed="55" redAmber="1" endGreen="20" amber="3" clearTm="2" callDetPortNo="30"/>
    <signalGroup no="4" endRed="25" endGreen="45" amber="0"/>
  </sgs>
</signalController>
<signalController no="9" type="FIXEDTIMESIMPLE" active="false"/>
""",
        heads="""\
<signalHead no="1" lane="1 1" pos="40" sg="7 2"/>
<signalHead no="2" lane="1 1" pos="40" sg="7 2"/>
<signalHead no="3" lane="2 1" pos="10" sg="7 4"/>
<signalHead no="4" lane="1 2" pos="20" sg="9 1"/>
""",
        detectors="""\
<detector no="5" sc="7" portNo="30" lane="1 1" pos="30" length="4" type="STANDARD"/>
<detector no="6" sc="7" portNo="30" lane="1 1" pos="70" length="2" type="STANDARD"/>
""",
    )
    output = tmp_path / "gmns"
    tables = vissim_gmns(source, output, inc_fields=inc_fields)

    assert set(tables["link"].link_id) == {"1[0]", "1[1]", "2"}
    controller = tables["signal_controller"].set_index("controller_id")
    assert controller.active.to_dict() == {"7": True, "9": False}
    plan = tables["signal_timing_plan"].iloc[0]
    assert (plan.timing_plan_id, plan.cycle_length) == ("7:1", 60)
    phases = tables["signal_timing_phase"].set_index("signal_phase_num")
    assert phases.loc[2, ["green_start_s", "min_green", "clearance"]].tolist() == [
        56,
        24,
        5,
    ]
    assert tables["signal_coordination"].offset.tolist() == [5]

    signalized = (
        tables["movement"].loc[tables["movement"].ctrl_type.eq("signal")].iloc[0]
    )
    assert (signalized.ib_link_id, signalized.start_ib_lane, signalized.ob_link_id) == (
        "1[0]",
        2,
        "1[1]",
    )
    assert tables["node"].loc[
        tables["node"].ctrl_type.eq("signal"), "node_id"
    ].tolist() == [signalized.node_id]
    with (output / "signal_phase_mvmt.csv").open(
        encoding="utf-8", newline=""
    ) as csv_file:
        rows = list(DictReader(csv_file))
    assert [
        (row["timing_phase_id"], row["mvmt_id"], row["link_id"]) for row in rows
    ] == [
        ("7:1:2", str(signalized.mvmt_id), ""),
        ("7:1:4", "", "2"),
    ]
    detector = tables["signal_detector"].iloc[0]
    assert tables["signal_detector"].detector_id.tolist() == ["5"]
    assert (detector.link_id, detector.start_lane, detector.signal_phase_num) == (
        "1[0]",
        2,
        2,
    )
    assert (detector.ref_node_id, detector.det_zone_lr, detector.det_zone_back) == (
        signalized.node_id,
        6,
        10,
    )
    locations = tables["location"].set_index("loc_id")
    assert locations.link_id.to_dict() == {"5": "1[0]", "6": "1[1]"}
    assert locations.lr.tolist() == [30, 30]
    assert locations.lane_num.tolist() == [2, 2]
    assert locations.at["6", "ref_node_id"] == signalized.node_id
    if inc_fields:
        assert controller.at["7", "@type"] == "FIXEDTIMESIMPLE"
        assert phases.at[2, "@callDetPortNo"] == "30"
        assert [head["@no"] for head in json.loads(rows[0]["vissim_signal_heads"])] == [
            "1",
            "2",
        ]
        assert detector["@portNo"] == "30"
        assert locations.at["5", "@pos"] == "30"


def test_detector_without_controller_exports_its_gmns_location(tmp_path):
    source = _network(
        tmp_path,
        "",
        heads="",
        detectors='<detector no="3" lane="1 1" pos="16.25" length="2.5" type="PTCALLINGPOINT" name="Bus call" portNo="31"/>',
    )
    output = tmp_path / "gmns"

    tables = vissim_gmns(source, output)

    assert "signal_detector" not in tables
    with (output / "location.csv").open(encoding="utf-8", newline="") as csv_file:
        (location,) = DictReader(csv_file)
    assert (location["loc_id"], location["loc_type"], location["link_id"]) == (
        "3",
        "detector",
        "1",
    )
    assert location["ref_node_id"] == str(
        tables["link"].set_index("link_id").at["1", "from_node_id"]
    )
    assert (location["lr"], location["lane_num"], location["detector_length_m"]) == (
        "16.25",
        "2",
        "2.5",
    )
    assert (location["vissim_detector_name"], location["vissim_port_no"]) == (
        "Bus call",
        "31",
    )
    assert location["vissim_controller_id"] == ""


@pytest.mark.parametrize("embedded", [True, False], ids=["embedded", "sig-sidecar"])
def test_fixed_time_program_uses_selected_cycle_and_wraparound_green(
    tmp_path, embedded
):
    if embedded:
        payload = b64encode(FIXED_TIME_PROGRAMS.encode()).decode("ascii")
        supply = f'intSupplyData="{payload}"'
    else:
        (tmp_path / "timings.sig").write_text(FIXED_TIME_PROGRAMS, encoding="utf-8")
        supply = 'supplyFile2="#examples#older directory\\timings.sig"'
    source = _network(
        tmp_path, f'<signalController no="7" type="FIXEDTIME" progNo="2" {supply}/>'
    )

    tables = vissim_gmns(source)
    plan = tables["signal_timing_plan"].iloc[0]
    phase = tables["signal_timing_phase"].iloc[0]
    assert (plan.timing_plan_id, plan.cycle_length, plan.time_day) == (
        "7:2",
        60,
        "11111111_0000_2400",
    )
    assert (
        phase.signal_phase_num,
        phase.green_start_s,
        phase.min_green,
        phase.amber_s,
    ) == (2, 55, 17, 3)
    assert tables["signal_coordination"].offset.tolist() == [1.5]


def test_fixed_time_daily_schedule_exports_distinct_plans(tmp_path):
    payload = b64encode(FIXED_TIME_PROGRAMS.encode()).decode("ascii")
    source = _network(
        tmp_path,
        f'<signalController no="7" type="FIXEDTIME" progNo="1000" intSupplyData="{payload}"/>',
    )

    tables = vissim_gmns(source)
    plans = tables["signal_timing_plan"]
    assert plans.time_day.tolist() == ["11111111_0000_0010", "11111111_0010_2400"]
    assert plans.cycle_length.tolist() == [65, 60]
    phases = tables["signal_timing_phase"]
    assert phases.timing_plan_id.tolist() == plans.timing_plan_id.tolist()
    assert (
        tables["signal_phase_mvmt"].timing_phase_id.tolist()
        == phases.timing_phase_id.tolist()
    )


def test_missing_timing_file_keeps_signal_bindings_without_green_times(
    tmp_path, caplog
):
    source = _network(
        tmp_path,
        '<signalController no="7" type="FIXEDTIME" supplyFile2="missing.sig">'
        '<sGs><signalGroup no="2" minGreen="5" amber="3"/></sGs></signalController>',
    )

    tables = vissim_gmns(source)
    assert "missing .sig file" in caplog.text
    assert tables["signal_timing_plan"].cycle_length.isna().all()
    assert tables["signal_timing_phase"].min_green.isna().all()
    assert tables["signal_phase_mvmt"].mvmt_id.notna().sum() == 1
    assert tables["signal_coordination"].empty
    assert tables["signal_detector"].empty


def test_ring_barrier_patterns_keep_source_sequence_and_tenths_of_seconds(tmp_path):
    rbc = {
        "OffsetReference": "LeadingStartOfGreen",
        "Sequence": {"BarrierGroups": [{"RingGroups": [{"VehicleSignalGroups": [2]}]}]},
        "VehicleSignalGroups": [
            {
                "ID": 2,
                "MinGreen": 50,
                "MaxGreen1": 200,
                "Amber": 30,
                "RedClearance": 20,
                "VehExtension": 25,
            }
        ],
        "VehicleDetectors": [{"ID": 10, "CalledSGs": [2], "ExtendedSGs": [2]}],
        "PatternSchedule": {
            "PatternScheduleItems": [
                {"Pattern": None, "StartTime": 0},
                {"Pattern": 1, "StartTime": 6000},
            ]
        },
        "Patterns": [
            {
                "ID": 1,
                "Offset": 300,
                "CycleLength": 1200,
                "VehicleSignalGroupsInPattern": [
                    {
                        "VehicleSignalGroup": 2,
                        "Coordinated": True,
                        "OverridingMinGreen": 70,
                    }
                ],
            }
        ],
    }
    (tmp_path / "info.prbc").write_text(
        json.dumps({"Controller": rbc}), encoding="utf-8"
    )
    source = _network(
        tmp_path,
        '<signalController no="7" type="RINGBARRIERCONTROLLER" supplyFile1="#data#info.prbc"/>',
        detectors='<detector no="9" sc="7" portNo="10" lane="1 1" pos="30" length="2"/>',
    )

    tables = vissim_gmns(source)
    plans = tables["signal_timing_plan"]
    assert plans.time_day.tolist() == ["11111111_0000_0010", "11111111_0010_2400"]
    assert pd.isna(plans.cycle_length.iloc[0]) and plans.cycle_length.iloc[1] == 120
    phases = tables["signal_timing_phase"]
    assert phases[["ring", "barrier", "position"]].values.tolist() == [
        [1, 1, 1],
        [1, 1, 1],
    ]
    assert phases[
        ["min_green", "max_green", "clearance", "extension"]
    ].values.tolist() == [[5, 20, 5, 2.5], [7, 20, 5, 2.5]]
    coordination = tables["signal_coordination"].iloc[0]
    assert (
        coordination.coord_phase,
        coordination.coord_ref_to,
        coordination.offset,
    ) == (2, "begin_of_green", 30)
    assert tables["signal_detector"].detector_id.tolist() == ["9"]
