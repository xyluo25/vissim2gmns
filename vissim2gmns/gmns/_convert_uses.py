"""Export GMNS uses when Vissim supplies the required occupancy and PCE data."""

import pandas as pd

from vissim2gmns.func_lib.cvt_inpx import _inpx_records
from vissim2gmns.gmns._convert_attributes import (
    _number,
    named_fields,
    source_fields,
    standard_table,
    uda_names,
    vehicle_types_and_classes,
)


USE_COLUMNS = "use persons_per_vehicle pce special_conditions description".split()
GROUP_COLUMNS = "use_group uses description".split()


def add_use_fields(
    network: dict,
    source_links: dict[str, dict],
    source_lanes: dict[str, list[dict]],
    tables: dict[str, pd.DataFrame],
    inc_fields: bool,
) -> None:
    uses_by_type = {}
    definitions = uda_names(network, "VEHICLETYPE")
    use_rows = []
    for record in _inpx_records(network.get("vehicleTypes"), "vehicleType"):
        fields = named_fields(record, definitions)
        occupants = _number(fields.get("personspervehicle"))
        pce = _number(fields.get("pce"))
        if not (number := record.get("@no")) or occupants is None or pce is None:
            continue
        use = f"vissim_type_{number}"
        uses_by_type[number] = use
        row = {
            "use": use,
            "persons_per_vehicle": occupants,
            "pce": pce,
            "description": record.get("@name"),
            "special_conditions": fields.get("specialconditions"),
        }
        if inc_fields:
            row.update(source_fields(record, USE_COLUMNS))
        use_rows.append(row)
    if not use_rows:
        return

    tables["use_definition"] = standard_table(use_rows, USE_COLUMNS)
    vehicle_types, classes = vehicle_types_and_classes(network)
    group_rows = []
    for record in _inpx_records(network.get("vehicleClasses"), "vehicleClass"):
        number = record.get("@no")
        members = classes.get(number)
        if not members or not members <= uses_by_type.keys():
            continue
        row = {
            "use_group": f"vissim_class_{number}",
            "uses": ",".join(sorted(uses_by_type[member] for member in members)),
            "description": record.get("@name"),
        }
        if inc_fields:
            row.update(source_fields(record, GROUP_COLUMNS))
        group_rows.append(row)
    if group_rows:
        tables["use_group"] = standard_table(group_rows, GROUP_COLUMNS)

    uses_by_reference = {use: {use} for use in uses_by_type.values()}
    uses_by_reference.update(
        (row["use_group"], set(row["uses"].split(","))) for row in group_rows
    )
    link_definitions = uda_names(network, "LINK")
    allowed_at_link = {}
    for link_id, record in source_links.items():
        allowed = named_fields(record, link_definitions).get("alloweduses", "")
        tokens = [token.strip() for token in allowed.split(",")]
        if set(tokens) <= uses_by_reference.keys():
            allowed_at_link[link_id] = tokens
    if allowed_at_link:
        link_restrictions = {
            link_id: ",".join(tokens) for link_id, tokens in allowed_at_link.items()
        }
        tables["link"]["allowed_uses"] = tables["link"]["vissim_link_id"].map(
            link_restrictions
        )

    # Vissim permits a class to continue without changing lanes when every lane
    # is blocked for that class. Only narrower, resolvable restrictions apply.
    if vehicle_types != uses_by_type.keys():
        return
    permitted_by_lane = {}
    for link_id, lanes in source_lanes.items():
        blocked_by_lane = []
        for lane in lanes:
            blocked_records = lane.get("blockedVehClasses")
            references = _inpx_records(blocked_records, "intObjectRef") + _inpx_records(
                blocked_records, "objectRef"
            )
            blocked_classes = {reference.get("@key") for reference in references}
            if not blocked_classes <= classes.keys():
                break
            blocked = set().union(*(classes[ref] for ref in blocked_classes))
            if not blocked <= vehicle_types:
                break
            blocked_by_lane.append(blocked)
        if len(blocked_by_lane) != len(lanes):
            continue
        closed_everywhere = set.intersection(*blocked_by_lane)
        link_uses = allowed_at_link.get(link_id)
        for lane_num, blocked in enumerate(reversed(blocked_by_lane), start=1):
            if effective := blocked - closed_everywhere:
                permitted = {
                    uses_by_type[member] for member in vehicle_types - effective
                }
                if link_uses:
                    permitted.intersection_update(
                        set.union(*(uses_by_reference[use] for use in link_uses))
                    )
                if permitted:
                    permitted_by_lane[link_id, lane_num] = ",".join(sorted(permitted))
    if permitted_by_lane:
        section_link = tables["link"].set_index("link_id")["vissim_link_id"]
        lanes = tables["lane"]
        lanes["allowed_uses"] = [
            permitted_by_lane.get((section_link.at[lane.link_id], lane.lane_num))
            for lane in lanes.itertuples()
        ]
