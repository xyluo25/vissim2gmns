# vissim2gmns

**Convert PTV Vissim data to GMNS and GIS.**

Export road networks, vehicle trajectories, and inflow records with Python.

**[Quick start](#quick-start)** · [Choose a conversion](#choose-a-conversion) · [Read the Docs][docs]

<!-- project-badges-start -->

[![Latest PyPI version](https://img.shields.io/pypi/v/vissim2gmns?label=PyPI&labelColor=31443D&color=11634D)](https://pypi.org/project/vissim2gmns/)
[![Supported Python versions on PyPI](https://img.shields.io/pypi/pyversions/vissim2gmns?label=Python&labelColor=31443D&color=2F5D6B)](https://pypi.org/project/vissim2gmns/)
[![Wheel availability on PyPI](https://img.shields.io/pypi/wheel/vissim2gmns?label=Wheel&labelColor=31443D&color=2F5D6B)](https://pypi.org/project/vissim2gmns/#files)
[![Latest GitHub release date](https://img.shields.io/github/release-date/xyluo25/vissim2gmns?display_date=published_at&label=GitHub%20release&labelColor=31443D&color=2F5D6B)](https://github.com/xyluo25/vissim2gmns/releases/latest)
[![Total package downloads](https://static.pepy.tech/badge/vissim2gmns)](https://pepy.tech/projects/vissim2gmns)
[![Latest Read the Docs build status](https://img.shields.io/readthedocs/vissim2gmns/latest?label=Docs%20build&labelColor=31443D&color=2F5D6B)](https://vissim2gmns.readthedocs.io/en/latest/)
[![GitHub contributor count](https://img.shields.io/github/contributors/xyluo25/vissim2gmns?label=Contributors&labelColor=31443D&color=2F5D6B)](https://github.com/xyluo25/vissim2gmns/graphs/contributors)

<!-- project-badges-end -->

![The bundled intersection as a Vissim network and as exported GMNS links and nodes](https://raw.githubusercontent.com/xyluo25/vissim2gmns/main/docs/image/README/vissim-gmns-preview.png)

<a name="how-to-use-the-tool"></a>

## Quick start

Install the published package from PyPI with Python 3.10 or newer.

```bash
pip install vissim2gmns
```

The examples below use the 1.6 API. Check the available version on [PyPI][pypi].

Download the [sample intersection network][sample-inpx] and run this example from the folder where you saved `xl_002_001.inpx` to export General Modeling Network Specification (GMNS) tables.

```python
from vissim2gmns import vissim_gmns

tables = vissim_gmns("xl_002_001.inpx")
print(tables["link"].head())
```

The example writes `node.csv`, `link.csv`, `lane.csv`, `movement.csv`, `config.csv`, and any applicable optional tables to `gmns_output/` beside the INPX file. The same tables are returned as pandas DataFrames. For a repeat export, use a fresh destination because GMNS CSVs are protected from overwrites.

<a name="background-knowledge-before-use-this-tool"></a>

## Choose a conversion

| Source files | Result | Python function |
| --- | --- | --- |
| `.inpx` network | GMNS network tables in CSV | `vissim_gmns()` |
| `.inpx` network | CSV and GeoJSON for road links and lanes, plus optional shapefiles | `vissim_inpx()` |
| `.fzp` vehicle records + matching `.inpx` | Vehicle positions in GeoJSON, CSV, or shapefile | `vissim_fzp()` |
| `.fhz` vehicle entry records | Vehicle inflow table in CSV | `vissim_fhz()` |

The default destination is `gmns_output/` under the input file's folder for `vissim_gmns()` and `output/` under the primary input file's folder for the other converters. Pass `output_dir` to choose another directory or `output_dir=""` to work in memory. [API reference][api]

<details>
<summary>GIS and vehicle record examples</summary>

Point `sample` to the folder containing the [bundled intersection files][sample] or your own input files.

```python
from pathlib import Path

import vissim2gmns as vg

sample = Path("datasets/one_intersection")
network = sample / "xl_002_001.inpx"

vg.vissim_inpx(network, output_dir="gis_output", save_geojson=True)
vg.vissim_fzp(sample / "xl_002_001.fzp", network, output_dir="gis_output")
vg.vissim_fhz(sample / "xl_002_001.fhz", output_dir="gis_output")
```

The INPX call writes CSV and GeoJSON link and lane layers. The FZP call writes GeoJSON vehicle positions. The FHZ call writes a CSV of vehicle entries. [Conversion options][quick-docs]

</details>

### Create lane centerlines

<!-- lane-geometry-example-start -->

Pass the link centerline as WGS 84 `(longitude, latitude)` pairs in the direction of travel. Give lane widths in meters, starting with the rightmost lane.

```python
from vissim2gmns import create_lane_geometries

centerline = [(-111.935, 33.421), (-111.934, 33.421)]
widths_m = [3.25, 3.5, 3.75]  # Rightmost, middle, leftmost
lanes = create_lane_geometries(centerline, num_lanes=3, lane_width=widths_m)

for lane_number in sorted(lanes):
    print(lane_number, lanes[lane_number].wkt)
```

The returned dictionary maps lane numbers to WGS 84 Shapely `LineString` objects. In the WKT output below, `1` is the leftmost lane (`lanes[1]`), `2` is the middle lane, and `3` is the rightmost lane.

```text
1 LINESTRING (-111.93500000017443 33.42103042953729, -111.93399999982557 33.42103042953729)
2 LINESTRING (-111.93499999998708 33.420997745960186, -111.93400000001293 33.420997745960186)
3 LINESTRING (-111.93499999981267 33.42096731642275, -111.93400000018734 33.42096731642275)
```

<!-- lane-geometry-example-end -->

<a name="export-a-vissim-network-to-gmns"></a>

## GMNS export details

In the mapping below, `@` marks an XML attribute and `/` separates nested INPX elements. For example, `link/@no` is the value of `no` on a `<link>` element. [Read the Docs mapping][gmns-mapping] · [GMNS specification][gmns]

<details>
<summary>INPX fields to core GMNS tables</summary>

<!-- gmns-core-mapping-start -->

| INPX records or fields | GMNS table and fields | How the values are set |
| --- | --- | --- |
| `links/link` geometry, connector attachments, and control positions | `node.csv` · `node_id`, `x_coord`, `y_coord` · `link.csv` · `from_node_id`, `to_node_id` | Topology nodes come from link endpoints, connector attachment stations, and supported control positions. Geometry accepts `linkPolyPts/linkPolyPoint` and legacy `points3D/point3D`. |
| Geometry point `@z` or `@zOffset`, `link/@level`, and `levels/level/@zCoord` or `@height` | `node.csv` · `z_coord` | Use absolute point elevations or add point offsets to the level elevation, then interpolate elevation at each node. |
| `nodes/node` attributes, `linkSegs/linkSegment`, or `geometry/points/point` | `node.csv` · `name`, `node_type`, `zone_id` | A unique match supplies the name and node type from `@name` and a named value such as `@nodeType`. The exporter uses `zone_id` or `@anmZoneNo` when the referenced zone is exported. |
| `link/@no`, `link/@name`, and link geometry | `link.csv` · `link_id`, `vissim_link_id`, `name`, `geometry`, `length`, `directed`, `dir_flag` | Roads and connectors become directed links. Split sections use IDs such as `3[0]` and `3[1]` and retain `3` in `vissim_link_id`. Geometry is WKT and lengths are in kilometers. |
| `link/@gradient`, point elevations, and `netPara/@linkGradBas` or `@useGradFromZCoord` | `link.csv` · `grade` | Use a valid source grade in percent. Derive the grade from section elevations when requested by the INPX settings or when no source grade is available. |
| `link/@mesoSpeed` with `@mesoSpeedModel="LINKBASED"` | `link.csv` · `free_speed` | Use the link-based mesoscopic speed in km/h when an explicit free-flow speed has not been supplied. |
| Named link attributes or `link/uda` values referenced by `userDefinedAttributes/userDefinedAttribute` | `link.csv` · `capacity`, `free_speed`, `grade`, `facility_type`, `bike_facility`, `ped_facility`, `parking`, `toll`, `jurisdiction`, `row_width` | Match supported GMNS names to source attributes or to the short or long names of stored user-defined fields. Supply values in the GMNS units, such as passenger-car equivalents per hour per lane for `capacity`. |
| `link/@isPedArea` and `lanes/lane/@width` | `link.csv` · `lanes`, `facility_type`, `row_width` | Export Viswalk pedestrian areas with zero motor vehicle lanes and default the facility type to `pedestrian_area`. Use the sum of the lane widths as a fallback for `row_width` when every width is available. |
| `lanes/lane` order and `lane/@width` | `lane.csv` · `lane_id`, `link_id`, `lane_num`, `width` | Number lanes from left to right in GMNS and retain the original Vissim lane index as the lane ID suffix. Widths are in meters. |
| `lane/noLnChL/@allVehTypes`, `lane/noLnChR/@allVehTypes`, or `@noLnChLAllVehTypes` and `@noLnChRAllVehTypes` | `lane.csv` · `l_barrier`, `r_barrier` | Record an all-vehicle lane-change ban as `regulatory`. A valid explicit barrier value takes precedence. |
| `lane/blockedVehClasses` and named link `allowed_uses` | `lane.csv` and `link.csv` · `allowed_uses` | Derive lane permissions from class restrictions when all vehicle types have use definitions. A link's named use list must reference exported uses or use groups. |
| Connector `fromLinkEndPt`, `toLinkEndPt`, lane `fromLanes` and `toLanes` references, and connector `@name` | `movement.csv` · `mvmt_id`, `node_id`, `ib_link_id`, `ob_link_id`, `start_ib_lane`, `start_ob_lane`, `name`, `type` | Assign a movement ID to each resolved lane pair at connector attachments, including legacy `@lane` references. Preserve the connector name when available. Through movements connect lanes across sections split from the same link. |
| `signalHead`, `stopSign`, and unconditional forward `priorityRule` with `conflictMarkers` for all vehicle types | `movement.csv` and `node.csv` · `ctrl_type` | Add control at the affected lane positions and nodes. Values include `signal`, `stop`, `signal_with_RTOR`, and `yield` where applicable. |
| `network/@name` or the INPX filename, plus `netPara/refPointMap` and `netPara/refPointNet` | `config.csv` · `dataset_name`, `crs`, `geometry_field_format`, `short_length`, `long_length`, `speed` | Use WGS 84 (EPSG:4326) with usable reference points and local meter coordinates otherwise. The config records WKT geometry, meters for short lengths and elevations, kilometers for link lengths, and km/h for speeds. |

<!-- gmns-core-mapping-end -->

</details>

<details>
<summary>INPX records to optional GMNS tables</summary>

<!-- gmns-optional-mapping-start -->

A numbered `signalController` creates all six signal CSVs. Individual files can contain just headers when the row conditions below are unmet. Detector records can also produce a header-only `location.csv` when every location is skipped.

| GMNS table | INPX records or fields | Output fields and row conditions |
| --- | --- | --- |
| `signal_controller.csv` | `signalControllers/signalController` with `@no`, `@name`, `@type`, and `@active` | A numbered controller supplies `controller_id`, `name`, `vissim_type`, and `active`. Inactive controllers are included. |
| `signal_timing_plan.csv` | Active `signalController` records, embedded Vissig data or `.sig` files for fixed-time controllers, or JSON `.prbc` files for ring-barrier controllers | An active controller supplies plans from the selected program or falls back to native INPX settings. The plan supplies `cycle_length` and `time_day` when available. |
| `signal_timing_phase.csv` | `signalController/sgs/signalGroup` or `sGs/signalGroup`, loaded program phases, and valid `signalHead/@sg` references | Each resolved `signal_phase_num` is assigned to a timing plan. Group-based programs can supply fields such as `min_green` and `clearance`. Missing `ring`, `barrier`, or `position` values default to zero. |
| `signal_phase_mvmt.csv` | `signalHeads/signalHead` with `@sg`, `@lane`, and `@pos` | A valid road head associates `timing_phase_id` with the controlled `mvmt_id`. A valid pedestrian head associates the phase with its `link_id`. |
| `signal_coordination.csv` | Native controller offset or offset from the loaded timing program | A timing plan supplies a valid `offset` in seconds. Selected stage-based Vissig programs can supply cycle length and offset. |
| `signal_detector.csv` | `detectors/detector` with `@sc`, `@portNo`, `@lane`, `@pos`, and optional `@length` | The controller and port resolve to an exported `signal_phase_num`. A downstream head for the same controller and lane anchors the detector's distance `det_zone_lr` from the stop line. |
| `location.csv` | `detector`, `stopSign`, `priorityRule`, `parkingLot`, `ptStop`, `dataCollectionPoint`, `desSpeedDecision`, `reducedSpeedArea`, and `vehicleTravelTimeMeasurement/start` and `end` | Resolve `@pos` on the source `@lane` or `@link` to a GMNS `link_id`. `ref_node_id` identifies the link's start node, and `lr` is the distance in meters from that node. A valid detector can appear here without a signal phase assignment. |
| `zone.csv` | `zones/zone/@no`, `@name`, or a `parkingLot/@zone` reference | A numbered zone supplies `zone_id` and `name`. A located parking lot can also supply a positive `zone_id`. |
| `segment.csv` | `desSpeedDecision` and `reducedSpeedArea` tied to `desSpeedDistribution`, lane and class assignments, and simulation timing | The same median desired speed must apply to every lane and defined vehicle type throughout the simulation. A local `free_speed` override uses `start_lr` and `end_lr` measured from the GMNS link's start node. A full-section speed can populate `link.free_speed` directly. |
| `use_definition.csv` | `vehicleTypes/vehicleType` with named `persons_per_vehicle` and `pce` values | A numbered vehicle type with valid nonnegative values for persons per vehicle and passenger-car equivalents produces a `use` ID. Stored user-defined attributes can supply either value. |
| `use_group.csv` | `vehicleClasses/vehicleClass` with member references in `vehTypes` | A class with at least one member produces a `use_group` and its `uses` list when each member has an exported use definition. |

When timing supply is unavailable, controller, group, and head records can still produce signal associations with blank timing fields.

<!-- gmns-optional-mapping-end -->

</details>

<!-- gmns-source-fields-start -->

With `inc_fields=True`, source attributes are appended after the GMNS columns in both the CSVs and the returned DataFrames. Nested XML is stored as JSON, and source names that collide with output columns get an `inpx_` prefix. On split link and lane rows, `geom` retains the unsplit source WKT. `lane_index` retains the Vissim lane number. The location records preserve the original lane-, class-, or time-specific speed controls as source attributes. Both export modes use the same standard values, and optional fields without a valid source value stay blank.

<!-- gmns-source-fields-end -->

See the definitions for [links][gmns-links], [movements][gmns-movements], [segments][gmns-segments], [signals][gmns-signals], [locations][gmns-locations], and [vehicle uses][gmns-vehicle-use]. For Vissim inputs, see [link attributes][vissim-links], [pedestrian areas][vissim-pedestrians], [speed controls][vissim-speeds], and [fixed-time programs][vissim-signals].

## Project links

[PyPI releases][pypi] · [Changelog][changelog] · [Report an issue][issues]

vissim2gmns is released under the [MIT License][license]. If you use it in research, cite the [Zenodo record][citation].

<a name="convert-a-vissim-network-to-sumo"></a>

[vissim2geojson][predecessor] was the predecessor to this package. The [archived SUMO guide][sumo] covers network, demand, signal, and reference-network exports in an earlier revision.

[docs]: https://vissim2gmns.readthedocs.io/en/latest/
[api]: https://vissim2gmns.readthedocs.io/en/latest/pages/api_reference.html
[quick-docs]: https://vissim2gmns.readthedocs.io/en/latest/pages/quick_start.html
[gmns-mapping]: https://vissim2gmns.readthedocs.io/en/latest/pages/inpx_gmns_mapping.html
[sample]: https://github.com/xyluo25/vissim2gmns/tree/main/datasets/one_intersection
[sample-inpx]: https://raw.githubusercontent.com/xyluo25/vissim2gmns/main/datasets/one_intersection/xl_002_001.inpx
[gmns]: https://zephyr-data-specs.github.io/GMNS/
[gmns-movements]: https://zephyr-data-specs.github.io/GMNS/spec/movement/
[gmns-links]: https://zephyr-data-specs.github.io/GMNS/spec/link/
[gmns-segments]: https://zephyr-data-specs.github.io/GMNS/spec/segment/
[gmns-signals]: https://zephyr-data-specs.github.io/GMNS/#signals
[gmns-locations]: https://zephyr-data-specs.github.io/GMNS/spec/location/
[gmns-vehicle-use]: https://zephyr-data-specs.github.io/GMNS/spec/use_definition/
[vissim-links]: https://cgi.ptvgroup.com/vision-help/VISSIM_2026_EN-DE/en-us/Content/5_Netzbearbeiten/Strassennetz_Strecken_Attr.htm
[vissim-pedestrians]: https://cgi.ptvgroup.com/vision-help/VISSIM_2026_EN-DE/en-us/Content/8_VISWALK/Strecken_als_Fugaeflae_mod.htm
[vissim-speeds]: https://cgi.ptvgroup.com/vision-help/VISSIM_2026_EN-DE/en-us/Content/5_Netzbearbeiten/Strassennetz_Wunschg_vWunsch_aendern.htm
[vissim-signals]: https://cgi.ptvgroup.com/vision-help/VISSIM_2026_EN-DE/en-us/Content/5_Netzbearbeiten/LSASteuerungsverfahren_Festzeit.htm
[changelog]: https://github.com/xyluo25/vissim2gmns/blob/main/CHANGELOG.md
[issues]: https://github.com/xyluo25/vissim2gmns/issues
[license]: https://github.com/xyluo25/vissim2gmns/blob/main/LICENSE
[citation]: https://doi.org/10.5281/zenodo.15231559
[pypi]: https://pypi.org/project/vissim2gmns/
[predecessor]: https://pypi.org/project/vissim2geojson/
[sumo]: https://github.com/xyluo25/vissim2gmns/blob/26b6a789f348519459116ce75ffc7566a6348ddf/README.md#convert-a-vissim-network-to-sumo
