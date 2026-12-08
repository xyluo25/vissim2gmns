"""Convert INPX signal controls and timings to the GMNS signal tables."""

import json
import logging
from base64 import b64decode
from binascii import Error as Base64Error
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd

from vissim2gmns.func_lib.cvt_inpx import _inpx_records
from vissim2gmns.gmns._convert_attributes import (
    LOCATION_COLUMNS,
    _integer,
    _number,
    section_start_at,
    source_fields,
    standard_table,
)


logger = logging.getLogger(__name__)
ALL_DAY = "11111111_0000_2400"
SECONDS_PER_DAY = 24 * 60 * 60
SIGNAL_COLUMNS = {
    "signal_controller": "controller_id name vissim_type active".split(),
    "signal_timing_plan": "timing_plan_id controller_id timeday_id time_day cycle_length".split(),
    "signal_timing_phase": (
        "timing_phase_id timing_plan_id signal_phase_num min_green max_green extension "
        "clearance walk_time ped_clearance ring barrier position green_start_s amber_s"
    ).split(),
    "signal_phase_mvmt": "signal_phase_mvmt_id timing_phase_id mvmt_id link_id protection".split(),
    "signal_coordination": (
        "coordination_id timing_plan_id controller_id coord_contr_id coord_phase coord_ref_to offset"
    ).split(),
    "signal_detector": (
        "detector_id controller_id signal_phase_num link_id start_lane end_lane ref_node_id "
        "det_zone_lr det_zone_front det_zone_back det_type"
    ).split(),
}
DETECTOR_STATION_TOLERANCE_M = 0.001


@dataclass(frozen=True)
class SignalHead:
    controller_id: str
    phase_num: int
    link_id: str
    lane_num: int | None
    station_m: float
    record: dict


@dataclass
class _Plan:
    program_id: str
    time_day: str = ALL_DAY
    cycle_s: float | None = None
    offset_s: float | None = None
    phases: dict[int, dict] = field(default_factory=dict)
    coord_phase: int | None = None
    coord_reference: str | None = None


def _signal_groups(controller: dict) -> dict[int, dict]:
    group_data = controller.get("sgs") or controller.get("sGs") or {}
    return {
        number: group
        for group in _inpx_records(group_data, "signalGroup")
        if (number := _integer(group.get("@no"))) is not None
    }


def read_signal_heads(
    inpx: dict,
    lengths: dict[str, float],
    lane_counts: dict[str, int],
    pedestrian_links: set[str],
    tolerance_m: float,
) -> tuple[dict[str, dict], list[SignalHead]]:
    """Locate active signal heads and give each road head a stop-line station."""
    controllers = {
        controller["@no"]: controller
        for controller in _inpx_records(
            inpx.get("signalControllers"), "signalController"
        )
        if controller.get("@no")
    }
    heads = []
    skipped = 0
    for head in _inpx_records(inpx.get("signalHeads"), "signalHead"):
        group_reference = head.get("@sg", "").split()
        lane_reference = head.get("@lane", "").split()
        if len(group_reference) != 2 or len(lane_reference) != 2:
            skipped += 1
            continue
        controller_id, phase = group_reference
        controller = controllers.get(controller_id)
        if controller is not None and controller.get("@active") == "false":
            continue
        link_id, lane = lane_reference
        phase_num = _integer(phase)
        vissim_lane = _integer(lane)
        length_m = lengths.get(link_id, 0.0)
        station_m = _number(head.get("@pos"), maximum=length_m + tolerance_m)
        if (
            controller is None
            or phase_num is None
            or station_m is None
            or vissim_lane is None
            or not 1 <= vissim_lane <= lane_counts.get(link_id, 0)
        ):
            skipped += 1
            continue

        lane_num = None
        if link_id not in pedestrian_links:
            lane_num = lane_counts[link_id] + 1 - vissim_lane
            # Keep the stop line inside the controlled link, including heads at
            # a connector entrance where other lanes or turns share the node.
            margin = min(tolerance_m, length_m / 4)
            station_m = min(max(station_m, margin), length_m - margin)
        heads.append(
            SignalHead(controller_id, phase_num, link_id, lane_num, station_m, head)
        )
    if skipped:
        logger.warning(
            "Skipped %d Vissim signal heads with an invalid controller, lane or station.",
            skipped,
        )
    return controllers, heads


def _supply_file(source: Path, controller: dict, suffix: str) -> Path | None:
    for key, reference in controller.items():
        if not key.startswith("@supplyFile") or not reference.lower().endswith(suffix):
            continue
        relative_path = (
            reference.split("#", 2)[-1] if reference.startswith("#") else reference
        )
        relative_path = Path(relative_path.replace("\\", "/"))
        candidates = [source.parent / relative_path]
        if reference.startswith("#"):
            candidates.append(source.parent / relative_path.name)
        for path in candidates:
            if path.is_file():
                return path
        logger.warning(
            "Vissim controller %s references a missing %s file: %s",
            controller["@no"],
            suffix,
            reference,
        )
    return None


def _daily_windows(changes: dict[float, str]) -> list[tuple[str, str]]:
    """Convert a daily schedule to GMNS minute intervals, retaining midnight wrap."""
    if not changes or any(
        not 0 <= time < SECONDS_PER_DAY or time % 60 for time in changes
    ):
        return []
    changes = {0: changes[max(changes)], **changes}
    times = sorted(changes)
    windows = []
    for start, end in zip(times, [*times[1:], SECONDS_PER_DAY]):
        start_hour, start_minute = divmod(int(start) // 60, 60)
        end_hour, end_minute = divmod(int(end) // 60, 60)
        windows.append(
            (
                changes[start],
                f"11111111_{start_hour:02d}{start_minute:02d}_{end_hour:02d}{end_minute:02d}",
            )
        )
    return windows


def _fixed_phase_timing(
    group: ET.Element,
    cycle_s: float,
    displays: dict[str, str],
    sequence: list[ET.Element],
) -> dict:
    commands = []
    for command in group.findall("cmds/cmd"):
        state = command.get("display")
        begin = _number(command.get("begin"), scale=1000, maximum=cycle_s)
        if state not in displays or begin is None:
            return {}
        commands.append((begin % cycle_s, state))
    if not commands:
        return {}
    commands.sort()
    if len(commands) != len({begin for begin, _ in commands}):
        return {}

    sequence_ids = [state.get("display") for state in sequence]
    fixed_s = {
        state.get("display"): _number(state.get("defaultDuration"), scale=1000)
        for state in sequence
        if state.get("isFixedDuration") == "true"
    }
    fixed_s.update(
        {
            state.get("display"): _number(state.get("duration"), scale=1000)
            for state in group.findall("fixedstates/fixedstate")
        }
    )
    if not sequence_ids and {displays[state] for _, state in commands} == {
        "GREEN",
        "RED",
    }:
        # Older simple .sig data can list the red/green commands and only the
        # fixed transition durations. The display types determine their order.
        display_by_state = {state: key for key, state in displays.items()}
        sequence_ids = [
            display_by_state[state]
            for state in ("RED", "REDAMBER", "GREEN", "AMBER")
            if state in display_by_state
            and (state in ("GREEN", "RED") or display_by_state[state] in fixed_s)
        ]

    intervals = []
    for index, (begin, state) in enumerate(commands):
        next_begin, next_state = commands[(index + 1) % len(commands)]
        if index == len(commands) - 1:
            next_begin += cycle_s
        if state in sequence_ids and next_state in sequence_ids:
            current_index = sequence_ids.index(state)
            following = (
                sequence_ids[current_index + 1 :] + sequence_ids[: current_index + 1]
            )
            between = following[: following.index(next_state)]
        elif not sequence_ids and not fixed_s:
            between = []
        else:
            return {}
        if any(
            display not in displays or fixed_s.get(display) is None
            for display in between
        ):
            return {}
        duration = next_begin - begin - sum(fixed_s[display] for display in between)
        if duration < -1e-8:
            return {}
        intervals.append((displays[state], begin, max(0, duration)))
        transition_start = begin + max(0, duration)
        for display in between:
            intervals.append(
                (displays[display], transition_start % cycle_s, fixed_s[display])
            )
            transition_start += fixed_s[display]

    green = [
        (begin, duration) for state, begin, duration in intervals if state == "GREEN"
    ]
    result = {
        "amber_s": sum(duration for state, _, duration in intervals if state == "AMBER")
    }
    if len(green) == 1:
        begin, duration = green[0]
        result.update(green_start_s=begin, min_green=duration)
    elif not green and all(state == "RED" for state, _, _ in intervals):
        result["min_green"] = 0
    return result


def _vissig_plans(source: Path, controller: dict, selected: str) -> list[_Plan]:
    embedded = controller.get("@intSupplyData")
    sig_file = None if embedded else _supply_file(source, controller, ".sig")
    if not embedded and sig_file is None:
        return []
    try:
        signal = (
            ET.fromstring(b64decode("".join(embedded.split()), validate=True))
            if embedded
            else ET.parse(sig_file).getroot()
        )
    except (Base64Error, ValueError, OSError, ET.ParseError) as error:
        logger.warning(
            "Cannot read Vissim fixed-time data for controller %s: %s",
            controller["@no"],
            error,
        )
        return []

    programs = {
        p.get("id"): p
        for p in signal.findall("progs/prog") + signal.findall("stageProgs/stageProg")
    }
    daily = next(
        (
            item
            for item in signal.findall("dailyProgLists/dailyProgList")
            if item.get("id") == selected
        ),
        None,
    )
    windows = [(selected, ALL_DAY)]
    if daily is not None:
        windows = _daily_windows(
            {
                time: row.get("prog_id")
                for row in daily.findall("dailyProgListItems/dailyProgListItem")
                if (time := _number(row.get("time"), scale=1000)) is not None
            }
        )
    if not windows or any(program_id not in programs for program_id, _ in windows):
        logger.warning(
            "Cannot express the selected fixed-time program %s for Vissim controller %s.",
            selected,
            controller["@no"],
        )
        return []

    displays = {
        display.get("id"): display.get("state", "")
        for display in signal.findall("signaldisplays/display")
    }
    sequences = {
        sequence.get("id"): sequence.findall("state")
        for sequence in signal.findall("signalsequences/signalsequence")
    }
    plans = []
    for program_id, time_day in windows:
        program = programs[program_id]
        plan = _Plan(
            program_id,
            time_day,
            cycle_s=_number(program.get("cycletime"), scale=1000, maximum=600),
            offset_s=_number(program.get("offset"), scale=1000),
        )
        for group in program.findall("sgs/sg"):
            number = _integer(group.get("sg_id"))
            if number is None:
                continue
            plan.phases[number] = (
                _fixed_phase_timing(
                    group,
                    plan.cycle_s,
                    displays,
                    sequences.get(group.get("signal_sequence"), []),
                )
                if program.tag == "prog" and plan.cycle_s
                else {}
            )
        plans.append(plan)
    return plans


def _native_plan(controller: dict, groups: dict[int, dict], selected: str) -> _Plan:
    cycle_s = _number(controller.get("@cycTm"), maximum=600) or None
    plan = _Plan(selected, cycle_s=cycle_s)
    controller_type = controller.get("@type")
    simple_fixed_time = controller_type == "FIXEDTIMESIMPLE"
    if cycle_s is not None:
        plan.offset_s = _number(controller.get("@offset"))
    if controller_type not in {
        "FIXEDTIMESIMPLE",
        "RAILWAYCROSSING",
        "TWOSTAGECONTROLLER",
        "PEDESTRIANCROSSING",
        "RAMPMETERINGCONTROLLER",
    }:
        return plan
    for number, group in groups.items():
        timing = {}
        amber = _number(group.get("@amber"), maximum=120)
        red_clearance = _number(
            group.get("@clearTm", group.get("@clearanceTime")), maximum=120
        )
        if (
            amber is not None
            and red_clearance is not None
            and amber + red_clearance <= 120
        ):
            timing["clearance"] = amber + red_clearance
        if amber is not None:
            timing["amber_s"] = amber
        if simple_fixed_time and cycle_s:
            end_green = _number(group.get("@endGreen"), maximum=cycle_s)
            end_red = _number(group.get("@endRed"), maximum=cycle_s)
            red_amber = _number(group.get("@redAmber", 0), maximum=cycle_s)
            if end_green is not None and end_red is not None and red_amber is not None:
                green_start = (end_red + red_amber) % cycle_s
                green = (end_green - end_red) % cycle_s - red_amber
                if green >= 0:
                    timing.update(green_start_s=green_start, min_green=green)
        elif not simple_fixed_time:
            for field_name, attr in (
                ("min_green", "@minGreen"),
                ("max_green", "@maxGreen"),
            ):
                if value := _number(group.get(attr)):
                    timing[field_name] = value
        plan.phases[number] = timing
    return plan


def _rbc_plans(
    source: Path, controller: dict
) -> tuple[list[_Plan], dict[int, set[int]]]:
    path = _supply_file(source, controller, ".prbc")
    if path is None:
        return [], {}
    try:
        rbc = json.loads(path.read_text(encoding="utf-8-sig"))["Controller"]
        return _read_rbc(rbc)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning(
            "Cannot read Vissim ring-barrier data for controller %s: %s",
            controller["@no"],
            error,
        )
        return [], {}


def _read_rbc(rbc: dict) -> tuple[list[_Plan], dict[int, set[int]]]:
    sequence = {}
    for barrier, item in enumerate(
        rbc.get("Sequence", {}).get("BarrierGroups", []), start=1
    ):
        for ring, group in enumerate(item.get("RingGroups", []), start=1):
            for position, number in enumerate(
                group.get("VehicleSignalGroups", []), start=1
            ):
                if ring <= 12 and barrier <= 12:
                    sequence[number] = {
                        "ring": ring,
                        "barrier": barrier,
                        "position": position,
                    }

    vehicle = {group["ID"]: group for group in rbc.get("VehicleSignalGroups", [])}
    pedestrian = {group["ID"]: group for group in rbc.get("PedestrianSignalGroups", [])}
    patterns = {str(pattern["ID"]): pattern for pattern in rbc.get("Patterns", [])}
    changes = {
        time: "free" if item.get("Pattern") is None else str(item["Pattern"])
        for item in rbc.get("PatternSchedule", {}).get("PatternScheduleItems", [])
        if (time := _number(item.get("StartTime"), scale=10)) is not None
    }
    windows = _daily_windows(changes) if changes else [("free", ALL_DAY)]
    if not windows or any(
        program_id != "free" and program_id not in patterns for program_id, _ in windows
    ):
        raise ValueError("Unsupported RBC time-of-day schedule.")

    plans = []
    for program_id, time_day in windows:
        pattern = patterns.get(program_id, {})
        selections = {
            item["VehicleSignalGroup"]: item
            for item in pattern.get("VehicleSignalGroupsInPattern", [])
        }
        coordinated = [
            number for number, choice in selections.items() if choice.get("Coordinated")
        ]
        plan = _Plan(
            program_id,
            time_day,
            cycle_s=_number(pattern.get("CycleLength"), scale=10, maximum=600) or None,
            offset_s=_number(pattern.get("Offset"), scale=10),
            coord_phase=_integer(coordinated[0], maximum=32)
            if len(coordinated) == 1
            else None,
            coord_reference={
                "LeadingStartOfGreen": "begin_of_green",
                "LaggingStartOfGreen": "begin_of_green",
            }.get(rbc.get("OffsetReference")),
        )
        for number, group in vehicle.items():
            choice = selections.get(number, {})
            max_green_key = (
                "MaxGreen3"
                if choice.get("UseMaxGreen3")
                else "MaxGreen2"
                if choice.get("UseMaxGreen2")
                else "MaxGreen1"
            )
            amber = _number(
                group.get("Amber", group.get("Yellow")), scale=10, maximum=120
            )
            red = _number(group.get("RedClearance"), scale=10, maximum=120)
            plan.phases[number] = {
                **sequence.get(number, {}),
                "min_green": _number(choice.get("OverridingMinGreen"), scale=10)
                or _number(group.get("MinGreen"), scale=10),
                "max_green": _number(choice.get("OverridingMaxGreen"), scale=10)
                or _number(group.get(max_green_key), scale=10),
                "extension": _number(
                    choice.get("OverridingVehExtension"), scale=10, maximum=120
                )
                or _number(group.get("VehExtension"), scale=10, maximum=120),
                "amber_s": amber,
                "clearance": amber + red
                if amber is not None and red is not None and amber + red <= 120
                else None,
            }
        for number, group in pedestrian.items():
            plan.phases[number] = {
                **sequence.get(group.get("Parent"), {}),
                "walk_time": _number(group.get("Walk"), scale=10, maximum=120),
                "ped_clearance": _number(
                    group.get("FlashingDontWalk"), scale=10, maximum=120
                ),
            }
        plans.append(plan)

    detectors = defaultdict(set)
    for kind in ("VehicleDetectors", "PedestrianDetectors"):
        for detector in rbc.get(kind, []):
            detectors[detector["ID"]].update(detector.get("CalledSGs", []))
            detectors[detector["ID"]].update(detector.get("ExtendedSGs", []))
    return plans, detectors


def convert_signals(
    source: Path,
    controllers: dict[str, dict],
    heads: list[SignalHead],
    detectors: list[dict],
    cuts_by_link: dict[str, list[float]],
    outgoing: dict[tuple[str, float], str],
    tables: dict[str, pd.DataFrame],
    *,
    inc_fields: bool,
) -> dict[str, pd.DataFrame]:
    """Build GMNS signal tables and preserve detector locations."""
    rows = {name: [] for name in SIGNAL_COLUMNS}
    links = tables["link"].set_index("link_id")
    movements = tables["movement"]
    movement_by_lane = defaultdict(list)
    if heads:
        for movement in movements.itertuples(index=False):
            movement_by_lane[movement.ib_link_id, movement.start_ib_lane].append(
                movement.mvmt_id
            )

    phase_movements = defaultdict(set)
    pedestrian_phases = defaultdict(set)
    heads_by_lane = defaultdict(list)
    phases_by_controller = defaultdict(set)
    source_heads = defaultdict(list)
    for head in heads:
        phase = (head.controller_id, head.phase_num)
        phases_by_controller[head.controller_id].add(head.phase_num)
        if head.lane_num is None:
            link_id = outgoing[head.link_id, 0.0]
            pedestrian_phases[phase].add(link_id)
            if inc_fields:
                source_heads[phase, "link_id", link_id].append(head.record)
            continue
        cuts = cuts_by_link[head.link_id]
        previous_cut = cuts[bisect_left(cuts, head.station_m) - 1]
        inbound = outgoing[head.link_id, previous_cut]
        lane_movements = movement_by_lane[inbound, head.lane_num]
        phase_movements[phase].update(lane_movements)
        if inc_fields:
            for movement_id in lane_movements:
                source_heads[phase, "mvmt_id", movement_id].append(head.record)
        heads_by_lane[head.controller_id, head.link_id, head.lane_num].append(
            (head.station_m, links.at[inbound, "to_node_id"])
        )

    controlled = {movement for group in phase_movements.values() for movement in group}
    if controlled:
        controlled_movements = movements["mvmt_id"].isin(controlled)
        movements["ctrl_type"] = (
            movements["ctrl_type"].astype("string").mask(controlled_movements, "signal")
        )
        nodes = tables["node"]
        controlled_nodes = nodes["node_id"].isin(
            movements.loc[controlled_movements, "node_id"]
        )
        nodes["ctrl_type"] = (
            nodes["ctrl_type"].astype("string").mask(controlled_nodes, "signal")
        )

    detector_ports = defaultdict(set)
    exported_phases = defaultdict(set)
    for controller_id, controller in controllers.items():
        active = controller.get("@active") != "false"
        controller_type = controller.get("@type", "")
        controller_row = {
            "controller_id": controller_id,
            "name": controller.get("@name", ""),
            "vissim_type": controller_type,
            "active": active,
        }
        if inc_fields:
            controller_row.update(
                source_fields(controller, SIGNAL_COLUMNS["signal_controller"])
            )
        rows["signal_controller"].append(controller_row)
        if not active:
            continue
        groups = _signal_groups(controller)
        selected = controller.get("@progNo") or "1"
        native = _native_plan(controller, groups, selected)
        plans = []
        if controller_type == "FIXEDTIME" or controller.get("@intSupplyData"):
            plans = _vissig_plans(source, controller, selected)
        elif controller_type == "RINGBARRIERCONTROLLER":
            plans, rbc_detectors = _rbc_plans(source, controller)
            for port, phases in rbc_detectors.items():
                detector_ports[controller_id, port].update(phases)
        for number, group in groups.items():
            for attribute in ("@callDetPortNo", "@chkOutDetPortNo"):
                if port := _integer(group.get(attribute)):
                    detector_ports[controller_id, port].add(number)

        for plan in plans or [native]:
            timing_plan_id = f"{controller_id}:{plan.program_id}"
            if len(plans) > 1:
                start_time = plan.time_day.split("_")[1]
                timing_plan_id += f":{start_time}"
            plan_row = {
                "timing_plan_id": timing_plan_id,
                "controller_id": controller_id,
                "time_day": plan.time_day,
                "cycle_length": plan.cycle_s,
            }
            if inc_fields:
                plan_row["vissim_program_id"] = plan.program_id
            rows["signal_timing_plan"].append(plan_row)
            if plan.offset_s is not None:
                rows["signal_coordination"].append(
                    {
                        "coordination_id": timing_plan_id,
                        "timing_plan_id": timing_plan_id,
                        "controller_id": controller_id,
                        "coord_phase": plan.coord_phase,
                        "coord_ref_to": plan.coord_reference,
                        "offset": plan.offset_s,
                    }
                )
            for number in sorted(
                groups.keys() | plan.phases.keys() | phases_by_controller[controller_id]
            ):
                exported_phases[controller_id].add(number)
                phase_id = f"{timing_plan_id}:{number}"
                phase_row = {
                    "timing_phase_id": phase_id,
                    "timing_plan_id": timing_plan_id,
                    "signal_phase_num": number,
                    "ring": 0,
                    "barrier": 0,
                    "position": 0,
                    **native.phases.get(number, {}),
                    **plan.phases.get(number, {}),
                }
                if inc_fields and number in groups:
                    phase_row.update(
                        source_fields(
                            groups[number], SIGNAL_COLUMNS["signal_timing_phase"]
                        )
                    )
                rows["signal_timing_phase"].append(phase_row)
                for field_name, references in (
                    ("mvmt_id", phase_movements[controller_id, number]),
                    ("link_id", pedestrian_phases[controller_id, number]),
                ):
                    for reference in sorted(references):
                        binding_row = {
                            "signal_phase_mvmt_id": len(rows["signal_phase_mvmt"]) + 1,
                            "timing_phase_id": phase_id,
                            field_name: reference,
                        }
                        if inc_fields:
                            binding_row["vissim_signal_heads"] = json.dumps(
                                source_heads[
                                    (controller_id, number), field_name, reference
                                ],
                                ensure_ascii=False,
                            )
                        rows["signal_phase_mvmt"].append(binding_row)

    mapped_ports = {
        key: phases & exported_phases[key[0]] for key, phases in detector_ports.items()
    }
    rows["signal_detector"], detector_locations = _detector_rows(
        detectors,
        mapped_ports,
        cuts_by_link,
        outgoing,
        links,
        heads_by_lane,
        inc_fields=inc_fields,
    )
    exported = {}
    if controllers:
        exported.update(
            (name, standard_table(rows[name], columns))
            for name, columns in SIGNAL_COLUMNS.items()
        )
        # Partially populated ID fields must stay integral in the CSVs.
        exported["signal_phase_mvmt"] = exported["signal_phase_mvmt"].astype(
            {"mvmt_id": "Int64"}
        )
        exported["signal_coordination"] = exported["signal_coordination"].astype(
            {"coord_phase": "Int64"}
        )
    if detectors:
        exported["location"] = standard_table(
            detector_locations, LOCATION_COLUMNS
        ).astype(
            {"lane_num": "Int64", "vissim_lane_num": "Int64", "vissim_port_no": "Int64"}
        )
    return exported


def _detector_rows(
    detectors: list[dict],
    detector_ports: dict[tuple[str, int], set[int]],
    cuts_by_link: dict[str, list[float]],
    outgoing: dict[tuple[str, float], str],
    links: pd.DataFrame,
    heads_by_lane: dict[tuple[str, str, int], list[tuple[float, int]]],
    *,
    inc_fields: bool,
) -> tuple[list[dict], list[dict]]:
    """Map detector stations once for the signal and location tables."""
    rows, locations = [], []
    invalid = 0
    unmapped = 0
    for detector in detectors:
        controller_id = detector.get("@sc")
        port_no = _integer(detector.get("@portNo"))
        lane = detector.get("@lane", "").split()
        detector_id = detector.get("@no")
        if not detector_id or len(lane) != 2:
            invalid += 1
            continue
        link_id, lane_index = lane
        cuts = cuts_by_link.get(link_id)
        if cuts is None:
            invalid += 1
            continue
        position = _number(
            detector.get("@pos"), maximum=cuts[-1] + DETECTOR_STATION_TOLERANCE_M
        )
        zone_length = _number(detector.get("@length", 0))
        vissim_lane = _integer(lane_index)
        if position is None or not vissim_lane:
            invalid += 1
            continue
        position = min(position, cuts[-1])
        section_start = section_start_at(cuts, position)
        section = outgoing[link_id, section_start]
        lane_count = links.at[section, "lanes"]
        if lane_count and vissim_lane > lane_count:
            invalid += 1
            continue
        # A Viswalk area has a GMNS link but no motor vehicle lanes.
        lane_num = lane_count + 1 - vissim_lane if lane_count else None
        locations.append(
            {
                "loc_id": detector_id,
                "link_id": section,
                "ref_node_id": links.at[section, "from_node_id"],
                "lr": position - section_start,
                "loc_type": "detector",
                "lane_num": lane_num,
                "det_type": detector.get("@type", ""),
                "detector_length_m": zone_length,
                "vissim_detector_name": detector.get("@name", ""),
                "vissim_lane_num": vissim_lane,
                "vissim_controller_id": controller_id,
                "vissim_port_no": port_no,
            }
        )
        if inc_fields:
            locations[-1].update(source_fields(detector, LOCATION_COLUMNS))

        signal_groups = detector_ports.get((controller_id, port_no), set())
        if not signal_groups or lane_num is None or zone_length is None:
            continue
        front_m = position + zone_length
        heads = heads_by_lane.get((controller_id, link_id, lane_num), [])
        next_head = min(
            (
                head
                for head in heads
                if head[0] >= front_m - DETECTOR_STATION_TOLERANCE_M
            ),
            default=None,
        )
        if next_head is None:
            unmapped += 1
            continue
        stop_m, node_id = next_head
        distance_m = max(0.0, stop_m - front_m)
        for phase in sorted(signal_groups):
            rows.append(
                {
                    "detector_id": f"{detector_id}:{phase}"
                    if len(signal_groups) > 1
                    else detector_id,
                    "controller_id": controller_id,
                    "signal_phase_num": phase,
                    "link_id": section,
                    "start_lane": lane_num,
                    "ref_node_id": node_id,
                    "det_zone_lr": distance_m,
                    "det_zone_front": distance_m,
                    "det_zone_back": max(0.0, stop_m - position),
                    "det_type": detector.get("@type", ""),
                }
            )
            if inc_fields:
                rows[-1].update(
                    source_fields(detector, SIGNAL_COLUMNS["signal_detector"])
                )
    if invalid:
        logger.warning(
            "Skipped %d Vissim detectors with an invalid link, lane or station.",
            invalid,
        )
    if unmapped:
        logger.warning(
            "Exported %d Vissim detectors as locations without a downstream stop line on their lane.",
            unmapped,
        )
    return rows, locations
