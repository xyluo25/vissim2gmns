# Vissim 2026 conversion audit

## Training examples

The audit found 375 INPX files under `C:\Users\Public\Documents\PTV Vision\PTV Vissim 2026\Examples Training`. Each generated bundle was written to a temporary directory. SUMO 1.21.0 loaded its network, routes, and additional definitions in a one-second smoke test with `--route-steps 0` to read the full route file. The audit checked the training directory inventory and the INPX checksums before and after conversion.

| Result | Before fixes | After fixes |
| --- | ---: | ---: |
| Converted and loaded in SUMO | 35 | 194 |
| Failed conversion or SUMO load for a file with links | 159 | 0 |
| Reported and skipped because the file has no links | 0 | 181 |
| Failed native import because the file has no links | 181 | 0 |

Of the 181 skipped inputs, 177 contain pedestrian areas. The other four are three emissions-distribution templates and the empty `RiMEA 0` example.

The fixes read the per-lane connector references and renamed speed distributions used by Vissim 2026. They preserve explicit lane additions and removals, split short sections that otherwise form SUMO self-loops, and report unassigned signal heads. Output names replace commas with underscores so SUMO can open them. When an input has a unique path and no routing decisions, the converter exports that path as vehicle demand. [Vissim connector attributes](https://cgi.ptvgroup.com/vision-help/VISSIM_2026_EN-DE/en-us/Content/5_Netzbearbeiten/Strassennetz_Verb_str_Attr.htm)

| Remaining diagnostic | Affected files |
| --- | ---: |
| Local coordinates because the map reference is missing or unusable | 124 |
| Signal controllers without an importable `.sig` file | 104 |
| Active conflict areas without an equivalent SUMO junction-priority rule | 33 |
| At least one input with no supported route | 27 |

The training folder contains zero `.sig` files. External Vissim controller behavior, Viswalk area demand, public transport lines, and advanced routing decisions remain outside the road export. Three examples with positive vehicle inputs produced no flows under the supported routing rules. All 194 exported bundles passed the load test. [Per-file errors and warnings](vissim_2026_conversion_warnings.jsonl)

## Chattanooga reference comparison

The source INPX contains 55 ordinary road links, 118 links named for individual junction movements, and 239 Vissim connectors. The earlier conversion represents the junction links and many split connector sections as separate SUMO road edges. After projection into the same coordinate system, sampled ground-truth roadway points are a median of 3.2 m from the nearest generated roadway centerline. The 95th-percentile distance is 5.1 m.

| Network metric | Supplied conversion | `chatt.net.xml` | Reference-backed export |
| --- | ---: | ---: | ---: |
| Regular edges | 995 | 55 | 55 |
| Internal edges | 1,213 | 0 | 0 |
| Junctions | 904 | 35 | 35 |
| Lane connections between regular edges | 1,621 | 183 | 183 |
| Signal programs | 0 | 6 | 6 |

The INPX references six external `.prbc` controller files that are absent from the supplied Chattanooga folder. The reference-backed export preserves `chatt.net.xml` byte for byte, including its lane geometry, speeds, connections, and six signal programs. It separately matches Vissim route traces and detector positions onto that network. [SUMO route trace matching](https://eclipse.dev/sumo/docs/Tools/Routes.html#tracemapperpy)

The export contains 104 of 106 static routes and 61 of 68 induction loops. Twelve routes start at the reference boundary because their Vissim approaches extend farther. Two routes from link 6 to link 84, seven induction loops, and both travel-time measurements remain unmatched. SUMO completed the 3,600-second run with 4,644 insertions, 4,626 completed trips, 18 vehicles still running, zero collisions, and zero teleports.
