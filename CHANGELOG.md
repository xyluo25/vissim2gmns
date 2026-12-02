## Unreleased

* `_vissim2sumo.py` and the SUMO package initializer expose the Vissim-to-SUMO pipeline. It writes the network, static demand, and detector files together and imports fixed-time programs from available `.sig` files.
* `vissim_to_sumo()` also writes a `.sumocfg` with paths relative to the configuration file. The README shows how to launch it, and both intersection integration tests ran SUMO from a separate working directory using the generated configuration.
* `_vissim2sumo.py` writes a Vissim-derived projection, offset, and geographic bounds to the SUMO network. It reuses `cvt_inpx.py` for reference points and `geocoding_vissim_coord.py` for the WGS84 conversion. Networks without usable reference points export in local coordinates and report the reason. Added projection and geographic trajectory coverage in `tests/test_vissim_to_sumo.py`.
* Updated `convert_vissimXML_flows_statRoutes.py`, `tls_vissimXML2SUMOnet_update.py`, and `convert_detectors2SUMO.py` to map routes, signals, and detectors on links split by `netconvert`. The converter reports unmapped routes and omits their share of input demand so the exported routes can run in SUMO.
* Added a usage example in `README.md` and regression coverage in `tests/test_vissim_to_sumo.py` for missing SUMO, failed conversions, and running the intersection with and without signal timings.
* Enabled package discovery in `pyproject.toml` so installed wheels include the converters and their scripts.
* All nine pytest cases and Ruff checks for the changed converter and tests passed. Native SUMO geographic export matched the Vissim coordinate conversion on the intersection and left-turn-priority samples. An earlier wheel smoke test ran the intersection for 90 seconds with 22 completed trips.
* `_vissim2sumo.py` retries imports on older SUMO versions that expect `link1` and `link2`. It translates the newer conflict-area attributes and right-of-way statuses in a temporary INPX copy. Added regression coverage in `tests/test_vissim_to_sumo.py` for both priority directions.
* With the legacy Aveiro Port import, SUMO 1.21.0 reported 488 connection assignment failures and the route converter logged 51 disconnected routes. That configuration completed 90 trips in 7,200 seconds.
* `_junction_geometry.py` rebuilds the single four-arm intersection from Vissim lane and turn shapes. Each approach has one stop line and all 12 movements in the intersection sample are retained. `tests/test_vissim_to_sumo.py` checks the connections and curve geometry against the INPX source.
* The rebuilt intersection ran for all 3,600 seconds in SUMO 1.21.0 with 1,053 completed trips and traffic on every movement. The sample's referenced `.sig` file is missing. The priority-controlled run logged nine yield teleports. All nine pytest cases and Ruff checks passed, and the Aveiro Port smoke test reproduced its 90 vehicle insertions.
* `_vissim2sumo.py` and `_link_topology.py` check native imports against the INPX topology and rebuild from source link shapes, connector stations, and lane indices when required. The fallback applies across INPX inputs, including networks with fixed-time signals or link elevations. The converter validates the rebuilt edge and lane-connection sets before writing the bundle and reports unmapped right-of-way rules.
* `convert_vissimXML_flows_statRoutes.py` maps full source paths, exports named static routes, and keeps route endpoints on rebuilt connector edges. `tls_vissimXML2SUMOnet_update.py` uses the source stations to map signal heads on rebuilt edges. The `.sumocfg` uses the source simulation period, and exported flow intervals end within that period.
* Regenerated Aveiro Port in `datasets/aveiro_port_net/sumo/`. SUMO retained all 581 road links, all 1,346 connectors, and all 179 static routes. The 7,200-second run completed 108 trips with zero collisions or teleports. The converter translated 219 of 340 active conflict areas into SUMO junction priorities. Regression tests in `test_vissim_to_sumo.py` cover Aveiro and a separate elevated network with a signal and a route that starts and ends on connectors.
* All 12 pytest cases and Ruff checks for the changed converters and tests passed. The left-turn-priority, multilane, and calibrated samples also loaded and ran in SUMO 1.21.0.
* `_vissim2sumo.py`, `_link_topology.py`, and the SUMO export scripts support Vissim 2026 per-lane connector mappings and speed distributions. The converter also handles looped sections, unassigned signal heads, and commas in output names. INPX files with no links produce a diagnostic, and vehicle inputs with a unique default route can produce flows.
* The Vissim 2026 training audit attempted all 375 INPX files. All 194 files with links converted and loaded in SUMO 1.21.0, and the 181 files without links were reported and skipped. The training directories were read-only during the audit. Results and remaining diagnostics are in `docs/validation/`.
* `_reference_network.py` adds the optional `reference_network` argument to the SUMO converter. It preserves the supplied SUMO model and maps the INPX routes and detector locations onto it. The Chattanooga export preserved all 55 road edges, 183 lane connections, and six signal programs, matched 104 of 106 static routes, and completed 4,626 trips with zero collisions or teleports.
* All 17 pytest cases and Ruff checks for the changed Python files passed. The generated training and Chattanooga test bundles were removed after verification.

## TODO

* [ ] add geocoding for INPX network
* [ ] add node, link and lanes
* [ ] add post analysis functions
* [ ] add .rsr: Table of Travel Times
* [ ] add .ovw: table of PT waiting times
* [ ] add .mer: Data collection
* [ ] add .lsa: Signal Changes protocol
* [ ] add .knr: Node Evalution

## Learning resources

* [ ]  https://github.com/brianhuey/vissim
