##############################################################
# Created Date: Wednesday, December 2nd 2026
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################

import logging
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.dom import minidom
from xml.etree import ElementTree as ET

from vissim2gmns.func_lib.cvt_inpx import extract_inpx_data
from vissim2gmns.func_lib.geocoding_vissim_coord import (
    VISSIM_EARTH_RADIUS_M,
    VISSIM_MERCATOR_CORRECTION,
    cvt_vissim_to_wgs1984,
)
from vissim2gmns.vissim2sumo._junction_geometry import write_single_junction_inputs
from vissim2gmns.vissim2sumo._link_topology import (
    has_connector_route_endpoints,
    native_topology_is_complete,
    validate_link_topology,
    write_link_topology_inputs,
)

logger = logging.getLogger(__name__)


def _run_conversion(
    stage: str,
    command: list[str],
    output_path: Path,
    env: dict[str, str],
    *,
    report_warnings: bool = True,
) -> str:
    """Run a SUMO tool and check that it produced the expected file."""
    try:
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except subprocess.CalledProcessError as error:
        details = (error.stderr or error.stdout or "").strip().splitlines()
        if details and "No module named 'sumolib'" in details[-1]:
            details.append(
                "Set SUMO_HOME to your SUMO installation or install sumolib."
            )
        if len(details) > 20:
            details = [*details[:10], "...", *details[-10:]]
        message = f"{stage} failed (exit code {error.returncode})."
        raise RuntimeError("\n".join([message, *details])) from error
    except OSError as error:
        raise RuntimeError(
            f"Could not start {stage} using {command[0]}: {error}"
        ) from error
    warnings = completed.stderr.strip()
    if warnings and report_warnings:
        logger.warning("%s reported: %s", stage, warnings)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"{stage} did not produce {output_path.name}.")
    return warnings


def _import_vissim_network(
    netconvert: str, source: Path, network: Path, env: dict[str, str]
) -> str:
    """Import the network with a compatibility retry for Vissim conflict areas."""
    command = [netconvert, "--vissim-file", str(source), "--output-file", str(network)]
    try:
        return _run_conversion(
            "Network conversion", command, network, env, report_warnings=False
        )
    except RuntimeError as error:
        cause = error.__cause__
        if not isinstance(cause, subprocess.CalledProcessError) or not any(
            f"Attribute '{link}' is missing in definition of a conflictArea"
            in (cause.stderr or "")
            for link in ("link1", "link2")
        ):
            raise

        inpx = ET.parse(source)
        legacy_priorities = {
            "AHASRIGHTOFWAY": "TWOYIELDSONE",
            "BHASRIGHTOFWAY": "ONEYIELDSTWO",
        }
        converted_areas = 0
        for conflict in inpx.findall("./conflictAreas/conflictArea"):
            attributes = conflict.attrib
            if "linkA" not in attributes or "linkB" not in attributes:
                continue
            if "link1" in attributes and "link2" in attributes:
                continue

            for modern, legacy in (
                ("linkA", "link1"),
                ("linkB", "link2"),
                ("visibLinkA", "visibLink1"),
                ("visibLinkB", "visibLink2"),
            ):
                if modern in attributes:
                    attributes[legacy] = attributes.pop(modern)
            status = attributes.get("status")
            if status in legacy_priorities:
                attributes["status"] = legacy_priorities[status]
            converted_areas += 1

        if not converted_areas:
            raise

        compatible_source = network.with_name(source.name)
        inpx.write(compatible_source, encoding="utf-8", xml_declaration=True)
        logger.info(
            "Retrying netconvert with %d translated conflict areas", converted_areas
        )
        network.unlink(missing_ok=True)
        command[2] = str(compatible_source)
        return _run_conversion(
            "Network conversion", command, network, env, report_warnings=False
        )


def _build_vissim_network(
    source: Path,
    inpx: ET.Element,
    imported_network: Path,
    netconvert: str,
    env: dict[str, str],
) -> None:
    """Keep a valid native import or rebuild the source lane topology."""
    import_warnings = ""
    modern_endpoints = inpx.find("./links/link/fromLinkEndPt[@link]") is not None
    if not modern_endpoints:
        try:
            import_warnings = _import_vissim_network(
                netconvert, source, imported_network, env
            )
        except RuntimeError as error:
            cause = error.__cause__
            if not isinstance(cause, subprocess.CalledProcessError) or (
                "No nodes loaded" not in (cause.stderr or "")
            ):
                raise
            imported_network.unlink(missing_ok=True)

    connector_endpoints = has_connector_route_endpoints(inpx)
    junction_inputs = None
    if imported_network.is_file() and not connector_endpoints:
        junction_inputs = write_single_junction_inputs(inpx, imported_network)

    rebuild_links = junction_inputs is None and (
        connector_endpoints
        or not imported_network.is_file()
        or any(
            diagnostic in import_warnings
            for diagnostic in (
                "Will not build edge",
                "Could not build connection",
                "Could not set connection",
            )
        )
        or not native_topology_is_complete(inpx, imported_network)
    )
    if rebuild_links:
        node_file, edge_file, connection_file = write_link_topology_inputs(
            inpx, imported_network
        )
        stage = "Vissim link topology conversion"
    elif junction_inputs:
        node_file, edge_file, connection_file = junction_inputs
        stage = "Intersection geometry conversion"
    else:
        if import_warnings:
            logger.warning("Network conversion reported: %s", import_warnings)
        return

    rebuilt_network = imported_network.with_name("rebuilt.net.xml")
    net_parameters = inpx.find("netPara")
    left_hand = (
        ["--lefthand"]
        if net_parameters is not None
        and net_parameters.get("trafReg") == "LEFTHANDTRAFFIC"
        else []
    )
    _run_conversion(
        stage,
        [
            netconvert,
            "--node-files",
            str(node_file),
            "--edge-files",
            str(edge_file),
            "--connection-files",
            str(connection_file),
            "--junctions.endpoint-shape",
            "--no-turnarounds",
            "--precision",
            "6",
            *left_hand,
            "--output-file",
            str(rebuilt_network),
        ],
        rebuilt_network,
        env,
    )
    if rebuild_links:
        validate_link_topology(rebuilt_network, edge_file, connection_file)
    rebuilt_network.replace(imported_network)


def _georeference_network(source: Path, network: Path) -> None:
    """Write the Vissim map reference into the SUMO network's location element."""
    net_parameters = (extract_inpx_data(str(source)) or {}).get("netPara", {})
    try:
        map_x, map_y, net_x, net_y = (
            float(net_parameters[point][axis])
            for point in ("refPointMap", "refPointNet")
            for axis in ("@x", "@y")
        )
        reference = (map_x, map_y, net_x, net_y)
        if not all(math.isfinite(value) for value in reference):
            raise ValueError("Reference coordinates must be finite.")
        if (map_x, map_y) == (net_x, net_y):
            raise ValueError("The map and network reference points are identical.")
        longitude, latitude = cvt_vissim_to_wgs1984(net_x, net_y, *reference)
        if not (-180 <= longitude <= 180 and -90 < latitude < 90):
            raise ValueError(
                "The map reference is outside the geographic coordinate range."
            )
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        logger.warning(
            "Exporting %s in local coordinates because its Vissim map reference is unavailable or invalid. %s",
            source.name,
            error,
        )
        return

    # Vissim scales local distances by the map latitude before applying its
    # Mercator correction. The corresponding projection maps directly to metres.
    map_to_local_scale = math.cos(math.radians(latitude))
    projection_scale = map_to_local_scale / VISSIM_MERCATOR_CORRECTION

    with minidom.parse(str(network)) as document:
        location = document.getElementsByTagName("location").item(0)
        if location is None:
            raise ValueError(
                f"The converted network has no <location> element: {network.name}"
            )
        if location.getAttribute("projParameter") not in ("", "!"):
            return

        offset_x, offset_y = map(float, location.getAttribute("netOffset").split(","))
        min_x, min_y, max_x, max_y = map(
            float, location.getAttribute("origBoundary").split(",")
        )
        # Combine netconvert's normalization with the projected map reference.
        georeferenced_offset = (
            offset_x + net_x - map_x * map_to_local_scale,
            offset_y + net_y - map_y * map_to_local_scale,
        )
        geographic_boundary = (
            *cvt_vissim_to_wgs1984(min_x, min_y, *reference),
            *cvt_vissim_to_wgs1984(max_x, max_y, *reference),
        )
        location.setAttribute("netOffset", ",".join(map(str, georeferenced_offset)))
        location.setAttribute("origBoundary", ",".join(map(str, geographic_boundary)))
        location.setAttribute(
            "projParameter",
            f"+proj=merc +R={VISSIM_EARTH_RADIUS_M} +k_0={projection_scale} +units=m +no_defs",
        )
        with network.open("w", encoding="utf-8") as output:
            document.writexml(output, encoding="UTF-8")
            output.write("\n")


class VISSIM2SUMO:
    """Convert a Vissim .inpx network and SUMO simulation inputs.

    Args:
        vissim_network: Path to the Vissim .inpx file.
        output_dir: Path to the directory where the SUMO files will be saved.
            Defaults to the directory containing the .inpx file.
        reference_network: Existing SUMO .net.xml to preserve as the network.
            Vissim routes and detectors are matched to its directed geometry.
        **kwargs: the additional parameters
    """

    def __init__(
        self,
        vissim_network: str | Path,
        output_dir: str | Path | None = None,
        *,
        reference_network: str | Path | None = None,
        **kwargs,
    ) -> None:
        self.vissim_network = Path(vissim_network).expanduser().resolve()
        self.output_dir = (
            Path(output_dir).expanduser().resolve()
            if output_dir
            else self.vissim_network.parent
        )
        self.reference_network = (
            Path(reference_network).expanduser().resolve()
            if reference_network
            else None
        )

    def vissim_to_sumo(self) -> str | None:
        """Convert the network, static demand, traffic lights, and detectors.

        Networks with Vissim map reference points include a geographic projection.

        Returns:
            The absolute path to the .net.xml network. The .rou.xml, .add.xml,
            and .sumocfg files are saved beside it. Returns None for an INPX
            without links or when netconvert is unavailable.
        """
        source = self.vissim_network
        if not source.is_file():
            raise FileNotFoundError(f"Vissim network file not found: {source}")
        if source.suffix.lower() != ".inpx":
            raise ValueError(f"Expected a Vissim .inpx file: {source}")
        reference = self.reference_network
        if reference is not None and not reference.is_file():
            raise FileNotFoundError(
                f"SUMO reference network file not found: {reference}"
            )

        env = os.environ.copy()
        sumo_home = env.get("SUMO_HOME")
        netconvert = None
        if sumo_home:
            netconvert = shutil.which("netconvert", path=str(Path(sumo_home) / "bin"))
        netconvert = netconvert or shutil.which("netconvert")
        if not netconvert and reference is None:
            print(
                "SUMO's netconvert was not found. Install Eclipse SUMO and set SUMO_HOME "
                "or add its bin directory to PATH."
            )
            return None

        inpx = ET.parse(source).getroot()
        if inpx.find("./links/link") is None:
            if inpx.find("./areas/*") is not None:
                logger.warning(
                    "Skipping %s because it contains pedestrian areas but no Vissim links.",
                    source.name,
                )
            else:
                logger.warning(
                    "Skipping %s because it contains no Vissim links.", source.name
                )
            return None

        unsupported = [
            description
            for tag, description in (
                ("pedestrianInputs", "Viswalk pedestrian inputs"),
                ("ptLines", "public transport lines"),
                ("vehicleRoutingDecisionsParking", "parking routing decisions"),
                ("vehicleRoutingDecisionsPartial", "partial routing decisions"),
                (
                    "vehicleRoutingDecisionsManagedLanes",
                    "managed-lane routing decisions",
                ),
            )
            if inpx.find(f"./{tag}/*") is not None
        ]
        if unsupported:
            logger.warning(
                "Skipping unsupported INPX demand: %s.", ", ".join(unsupported)
            )

        if netconvert and (
            not sumo_home or not (Path(sumo_home) / "tools" / "sumolib").is_dir()
        ):
            install_dir = Path(netconvert).resolve().parent.parent
            for candidate in (install_dir, install_dir / "share" / "sumo"):
                if (candidate / "tools" / "sumolib").is_dir():
                    env["SUMO_HOME"] = str(candidate)
                    break

        # SUMO treats commas in file arguments as list separators.
        stem = source.stem.replace(",", "_")
        network_name = f"{stem}.net.xml"
        if reference == self.output_dir / network_name:
            raise ValueError(
                "Choose an output directory separate from the SUMO reference network."
            )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        tools_dir = Path(__file__).resolve().parent

        # Keep the existing outputs intact if a conversion stage fails.
        with TemporaryDirectory(
            prefix=".vissim2sumo-", dir=self.output_dir
        ) as staging_dir:
            staging = Path(staging_dir)
            output_prefix = staging / stem
            imported_network = staging / "imported-net.xml"
            network = staging / network_name
            routes = staging / f"{stem}.rou.xml"
            detectors = staging / f"{stem}.add.xml"

            if reference is not None:
                shutil.copyfile(reference, network)
                mapping = staging / "reference-mapping.json"
                _run_conversion(
                    "SUMO reference matching",
                    [
                        sys.executable,
                        "-X",
                        "utf8",
                        "-m",
                        "vissim2gmns.vissim2sumo._reference_network",
                        "-V",
                        str(source),
                        "-S",
                        str(network),
                        "-o",
                        str(mapping),
                    ],
                    mapping,
                    env,
                )
                mapping_args = ("--reference-map", mapping)
                route_network = network
            else:
                _build_vissim_network(source, inpx, imported_network, netconvert, env)
                mapping_args = ()
                route_network = imported_network

            stages = [
                (
                    "Route and flow conversion",
                    "convert_vissimXML_flows_statRoutes.py",
                    ("-n", route_network, "-o", routes, *mapping_args),
                    routes,
                )
            ]
            if reference is None:
                stages.append(
                    (
                        "Traffic-light conversion",
                        "tls_vissimXML2SUMOnet_update.py",
                        ("-S", imported_network, "-o", output_prefix),
                        network,
                    )
                )
            stages.append(
                (
                    "Detector conversion",
                    "convert_detectors2SUMO.py",
                    ("-S", network, "-o", output_prefix, *mapping_args),
                    detectors,
                )
            )
            for stage, script, arguments, output in stages:
                _run_conversion(
                    stage,
                    [
                        sys.executable,
                        "-X",
                        "utf8",
                        str(tools_dir / script),
                        "-V",
                        str(source),
                        *map(str, arguments),
                    ],
                    output,
                    env,
                )

            if reference is None:
                _georeference_network(source, network)

            sumo_config = staging / f"{stem}.sumocfg"
            configuration = ET.Element("configuration")
            inputs = ET.SubElement(configuration, "input")
            ET.SubElement(inputs, "net-file", value=network.name)
            ET.SubElement(inputs, "route-files", value=routes.name)
            ET.SubElement(inputs, "additional-files", value=detectors.name)
            simulation = inpx.find("simulation")
            if simulation is not None and simulation.get("simPeriod"):
                ET.SubElement(
                    ET.SubElement(configuration, "time"),
                    "end",
                    value=simulation.attrib["simPeriod"],
                )
            ET.indent(configuration)
            ET.ElementTree(configuration).write(
                sumo_config, encoding="utf-8", xml_declaration=True
            )

            outputs = (routes, detectors, network, sumo_config)
            for output in outputs:
                target = self.output_dir / output.name
                if target.is_dir():
                    raise IsADirectoryError(
                        f"SUMO output path is a directory: {target}"
                    )
            for output in outputs:
                output.replace(self.output_dir / output.name)

        return str(self.output_dir / network_name)


if __name__ == "__main__":
    path_inpx = r"C:\Users\xh8\ORNL_Work\github_workspace\vissim2gmns\datasets\multilane_connect\vissim.inpx"
    path_inpx_sig = ""
    dir_sumo = None
    inst = VISSIM2SUMO(path_inpx)
    inst.vissim_to_sumo()
