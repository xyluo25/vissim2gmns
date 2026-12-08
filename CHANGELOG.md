## Unreleased

* Added seven live project badges to `README.md` and the Read the Docs overview in `docs/source/index.rst`. The overview reuses the README badges and wraps them on narrow screens using `docs/source/_static/docs-content.css`. Verified all seven live badges, their placement in the generated HTML, and strict HTML, EPUB, and LaTeX source builds.

* Updated the package summary in `pyproject.toml` to describe INPX network exports, FZP vehicle positioning, and FHZ inflow records. Built a wheel locally and verified its summary metadata.

* Configured `pytest` in `pyproject.toml` to import `vissim2gmns` from the checkout. Reproduced the standalone launcher's collection errors and verified that both `pytest` and `python -m pytest` report 46 passed and one skipped for the legacy SUMO converter.

* Made `pip install vissim2gmns` the first installation option in `README.md` and `docs/source/pages/_installation.rst`. Removed the README source-install steps, linked directly to the sample INPX, and identified the examples as using the 1.6 API. The strict Sphinx HTML build passed, and the README example exported all five core GMNS tables from a separate folder.

* Fixed pytest collection in `tests/test_vissim_to_sumo.py` by skipping the legacy SUMO tests when their converter is absent. Updated `.github/workflows/python-package.yml` to install the checkout and run `python -m pytest`. The local suite passed on Python 3.12 and 3.13 with 46 passed and one skipped on each version. GitHub Actions verification is pending.

* Fixed tutorial exports for INPX files with comments before the XML declaration, legacy `points3D` geometry, and empty connector lanes. `cvt_inpx.py` and `create_gmns.py` share link and lane parsing and report invalid XML with the source filename. Added regression coverage in `tests/test_inputs.py`. The tutorial produced GIS and GMNS exports for all five sample networks. Pytest reported 46 passed and one skipped because the legacy SUMO module is absent. Ruff and the strict Sphinx HTML build passed.

* Fixed the incremental Sphinx warning for `create_lane_geometries()` by listing the geometry reference pages explicitly in `docs/source/pages/api_reference.rst`. Reproduced the warning and verified clean and incremental strict HTML builds with Sphinx 8.2 and 9.2.

* Documented the expected WKT output for the leftmost, middle, and rightmost lanes in the shared `README.md` and Read the Docs quick-start example. Verified all three lines against a run and checked the rendered output in a strict Sphinx HTML build.

* Added a shared `create_lane_geometries()` example to `README.md` and `docs/source/pages/quick_start.rst`. It shows the package-level import, how to supply right-to-left widths, and how to read WKT centerlines by lane number. Ran the example and verified its rendering and API link in a strict Sphinx HTML build.

* Added `docs/source/_static/vissim2gmns-icon.png`, a high-contrast road and turn mark. Sphinx uses the same icon in the Read the Docs sidebar and browser tab. Strict HTML and EPUB builds passed, and browser checks verified the light and dark sidebars, mobile navigation, and legibility at 16 pixels.

* Updated the `create_lane_geometries()` API reference for the package-level import, WGS 84 inputs and outputs, lane numbering, and width handling. Verified the documented example and the existing API URL in a strict Sphinx HTML build.

* Simplified `docs/source/requirements.txt` to the four dependencies needed by the Sphinx build. Read the Docs installs the package and its runtime dependencies separately. Strict HTML, EPUB, and LaTeX source builds passed on Python 3.12.

* Default exports now write to `gmns_output/` beside the INPX for `vissim_gmns()` and to `output/` beside the primary input for `vissim_inpx()`, `vissim_fzp()`, and `vissim_fhz()`. Updated the converter docstrings, README, quick start, and path tests. Verified all four destinations from a separate working directory, all 42 non-SUMO tests, and the strict Sphinx HTML build.

* Polished the Read the Docs frontend in `docs/source/_static/docs.css`, `docs/source/_static/docs-content.css`, and the Sphinx layout template. The site follows the system light or dark preference and adds a sticky page outline on wide screens, with clearer field tables, code samples, and API signatures.
* Updated the Read the Docs dependency path and API references to match the current package. The API pages retain their existing URLs and older jump targets. Strict HTML, EPUB, and LaTeX source builds passed. Browser checks covered light and dark modes, section links, keyboard navigation, search, code copying, and the sample download.

* Updated the Read the Docs API reference and stub generator for the current package imports. Added the `extract_inpx_data()` page, preserved existing API URLs, and documented the CSV default and GeoJSON opt-in for `vissim_inpx()`. The old `save_vsv` keyword remains accepted. Strict Sphinx HTML, EPUB, and LaTeX source builds passed, along with all 42 non-SUMO tests.

* Added detailed INPX-to-GMNS field and table mappings in `README.md` and the linked Read the Docs page `docs/source/pages/inpx_gmns_mapping.rst`. Both render the same mapping, including the conditions that populate optional CSVs. Verified strict Sphinx HTML, EPUB, and LaTeX source builds.

* Documented the INPX record types and row eligibility for each optional GMNS table in the `vissim_gmns()` docstring in `create_gmns.py`.

* Redesigned `README.md` for GitHub with a source-install quick start, a conversion table, and expandable GMNS notes. Added `docs/image/README/vissim-gmns-preview.png` from the bundled intersection and linked the older SUMO guide to the revision that contains the converter. Verified the package install with local dependencies, both Python examples, and the desktop and mobile Markdown previews.

* Refreshed the Read the Docs homepage in `docs/source/index.rst` with four conversion paths, a map of the bundled intersection, and a downloadable example. Added responsive styling and keyboard navigation in `docs/source/_static/` and `docs/source/_templates/`.
* Clarified installation, supported inputs, output defaults, and API navigation in `docs/source/pages/`. Corrected the PyPI and license links. The Sphinx configuration and API generator preserve the existing URL for the renamed link projection helper.
* Verified strict Sphinx HTML, EPUB, and LaTeX builds, desktop and mobile browser behavior, and all five Python examples. Local PDF rendering is blocked by TinyTeX's missing `cmap.sty` package.

* `vissim_gmns()` reads the full INPX network and fills applicable GMNS fields from the source. The exporter now uses elevations, grades, named link attributes, speed controls, lane barriers, and intersection controls. Available records can also produce location, zone, segment, and vehicle use tables.
* `inc_fields=True` preserves source attributes and references after the GMNS columns across network, signal, and other matching tables. Nested XML is written as JSON. Updated `create_gmns.py`, the INPX reader, the GMNS converters, the README, and the quick start.
* Added GMNS network and signal regressions. All 41 non-SUMO tests passed. Verified both CSV export modes on all five bundled networks and checked network references on the 194 installed Vissim 2026 training networks with links. Full test collection still requires the missing `vissim2gmns.vissim2sumo` module.
* Removed the `VISSIM2GMNS` directory wrapper from `_vissim2geojson.py` and `__init__.py`. The README, `vissim2geojson_tutorial.py`, quick start, and API documentation now use `vissim_inpx()`, `vissim_fzp()`, `vissim_fhz()`, and `vissim_gmns()` directly.
* Removed the wrapper constructor test and updated the GMNS network and signal tests to call `vissim_gmns()`. All 38 non-SUMO tests passed. Ruff, the tutorial smoke test, and the Sphinx HTML build also passed. SUMO test collection requires `vissim2gmns.vissim2sumo`, which is absent from this checkout.
* `vissim_fzp()` accepts `start_end="start"` and forwards it to the lane projection helper. Updated the quick-start guide and verified both endpoints with a bundled vehicle record in `tests/test_inputs.py`. All 39 non-SUMO tests passed. The SUMO tests could not be collected because the module is absent from the checkout.
* `point_on_wkt_link_by_distance()` now honors `start_end` and clamps distances relative to the selected endpoint. Updated the FZP import and API reference to use the renamed helper.
* Added geodesic and endpoint regression coverage in `tests/test_link_projection.py`. All 38 non-SUMO tests passed, including the FZP conversion tests. The SUMO tests could not be collected because the module is absent from the checkout.
* `vissim_fzp()` and `vissim_fhz()` now write beside their respective inputs by default. The quick-start guide shows default, explicit, and in-memory destinations. A compatibility alias in `link_projection.py` supports the FZP converter after the projection helper rename.
* Verified both converters' destinations in `tests/test_inputs.py`. All 29 non-SUMO tests passed. The SUMO tests could not be collected because the module is absent from the checkout.
* `vissim_inpx()` in `cvt_inpx.py` now writes beside the input file by default. The exporter uses the input filename to name its CSV, GeoJSON, and shapefile outputs and honors the requested formats. FZP conversion reads the INPX in memory through `cvt_fzp.py`.
* Updated the INPX quick-start example and added tests for the default directory, explicit destinations, and in-memory use. All 23 non-SUMO tests passed. The SUMO tests could not be collected because the module is absent from the checkout. Ruff's unused-code findings matched the baseline.
* Added `inc_fields=False` to `vissim_gmns()` in `vissim2gmns/gmns/create_gmns.py`. Enable it to append original Vissim link and lane fields, source lane numbering, and WKT to the corresponding CSVs and DataFrames. The exporter reuses the INPX lane offsets in `cvt_inpx.py`, preserves nested data as JSON, and exposes `vissim_gmns()` and `create_gmns()` through the package initializer.
* Updated the GMNS usage in `README.md` and added tests for optional fields, split links, and pedestrian areas. All 19 non-SUMO tests passed. Verified both export modes on all five bundled networks and compared the intersection's fields with `vissim_inpx()`.
* `create_gmns()` now writes CSVs beside the input INPX by default. Updated `README.md` and added relative-path coverage in `tests/test_create_gmns.py`. All 17 non-SUMO tests and the Ruff checks for the changed Python files passed. The SUMO tests could not be collected because `vissim2gmns.vissim2sumo` is absent from the checkout.
* Corrected the signal module import in `vissim2gmns/gmns/create_gmns.py` to use `_convert_signal.py`. INPX detector objects now produce GMNS `location.csv` rows, including detectors without a signal phase assignment. The same detector positions are used for `signal_detector.csv` when a phase and stop line are available.
* Updated the README and detector regression tests. All 32 tests and the Ruff checks for the changed Python files passed. Verified all 80 bundled detector locations and all 529 detector locations from the Vissim 2026 training networks.
* Added `_convert_signal.py` and integrated it into `create_gmns()`. INPX networks with controllers produce six GMNS signal tables. Vehicle heads map to lane-level stop-line movements, pedestrian heads map to links, and detectors with known phase assignments and stop lines retain their positions.
* Updated `cvt_inpx.py` to load detectors for GMNS export and documented fixed-time, embedded Vissig, `.sig`, and JSON ring-barrier `.prbc` support in `README.md`. Missing timing resources leave timing values blank. Stage-based Vissig plans provide cycle lengths and offsets.
* Added `tests/test_gmns_signal.py` and extended the network export tests. All 31 tests passed. Verified signal table headers and references across all five bundled INPX networks and 194 Vissim 2026 training networks with links, including 104 with signal controllers. The changed GMNS code and tests passed Ruff. The INPX loader retained its existing unused import finding.
* Added `create_gmns()` in `vissim2gmns/gmns/create_gmns.py` and exposed it in `vissim2gmns/__init__.py`. It exports GMNS node, link, lane, movement, and config tables from INPX networks. Connector attachments split links as needed and preserve the Vissim link IDs and lane connections.
* Documented the export in `README.md` and added `tests/test_create_gmns.py` for older and Vissim 2026 connectors, end-of-link attachments, pedestrian areas, and output file protection. The export uses two-dimensional geometry and numbers up to 10 road lanes from left to right. Viswalk pedestrian areas are represented by links with their combined width when available.
* All 25 pytest cases and Ruff checks for the changed Python files passed. Verified the published GMNS headers and network references in all five bundled INPX exports and all 194 Vissim 2026 training networks with links.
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
* [x] export GMNS nodes, links, lanes, and movements
* [ ] add post analysis functions
* [ ] add .rsr: Table of Travel Times
* [ ] add .ovw: table of PT waiting times
* [ ] add .mer: Data collection
* [ ] add .lsa: Signal Changes protocol
* [ ] add .knr: Node Evalution

## Learning resources

* [ ]  https://github.com/brianhuey/vissim
