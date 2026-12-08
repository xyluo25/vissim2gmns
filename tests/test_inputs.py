# -*- coding:utf-8 -*-
##############################################################
# Created Date: Monday, February 19th 2024
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################

from __future__ import absolute_import
from itertools import islice
from pathlib import Path
from shutil import copyfile
import pytest

try:
    import vissim2gmns as vg
except Exception:
    import sys

    sys.path.append(str(Path(__file__).parent.parent))
    import vissim2gmns as vg


@pytest.mark.parametrize(
    "output_dir, options, extensions",
    [
        pytest.param(None, {}, ("csv",), id="default-subfolder"),
        pytest.param(
            "gis", {"save_csv": False, "save_geojson": True}, ("geojson",), id="geojson-only"
        ),
        pytest.param(
            "gis", {"isCsv": False, "isGeojson": True}, ("geojson",), id="legacy-format-flags"
        ),
        pytest.param(
            "gis", {"save_vsv": False, "save_geojson": True}, ("geojson",), id="legacy-csv-spelling"
        ),
        pytest.param("", {}, (), id="in-memory"),
    ],
)
def test_vissim_inpx_output_directory(
    tmp_path, monkeypatch, output_dir, options, extensions
):
    sample = (
        Path(__file__).resolve().parents[1]
        / "datasets"
        / "one_intersection"
        / "xl_002_001.inpx"
    )
    source_dir = tmp_path / "inputs"
    source_dir.mkdir()
    source = source_dir / "network.v1.inpx"
    copyfile(sample, source)
    monkeypatch.chdir(tmp_path)

    kwargs = options if output_dir is None else {**options, "output_dir": output_dir}
    inpx = vg.vissim_inpx(source.relative_to(tmp_path), **kwargs)

    assert inpx["links"] and inpx["lanes"]
    destination = source_dir / "output" if output_dir is None else tmp_path / output_dir
    expected = {
        destination / f"{source.stem}_inpx_{table}.{extension}"
        for table in ("links", "lanes")
        for extension in extensions
    }
    assert set(tmp_path.rglob(f"{source.stem}_inpx_*")) == expected
    if output_dir == "":
        assert not (source_dir / "output").exists()


def test_inpx_and_gmns_export_with_comments_before_xml_declaration(tmp_path):
    sample = (
        Path(__file__).resolve().parents[1]
        / "datasets"
        / "one_intersection"
        / "xl_002_001.inpx"
    )
    source = tmp_path / "commented.inpx"
    contents = (
        b"\xef\xbb\xbf<!-- Model notes for the test network. -->\r\n"
        b"<!-- Revision 1. -->\n\n" + sample.read_bytes()
    )
    source.write_bytes(contents)

    gis = vg.vissim_inpx(source)
    gmns = vg.vissim_gmns(source)

    assert gis is not None
    assert "1_1" in gis["lanes"]
    assert (tmp_path / "output" / "commented_inpx_links.csv").is_file()
    assert "1" in gmns["link"]["vissim_link_id"].values
    assert (tmp_path / "gmns_output" / "link.csv").is_file()
    assert source.read_bytes() == contents


@pytest.mark.parametrize(
    "contents",
    [
        pytest.param(
            b"<network><?xml version='1.0'?></network>",
            id="declaration-inside-network",
        ),
        pytest.param(
            b"<!-- Model notes -->\n<?xml version='1.0'?><network><links></network>",
            id="invalid-network-after-comment",
        ),
    ],
)
def test_vissim_gmns_reports_invalid_xml_without_creating_tables(tmp_path, contents):
    source = tmp_path / "invalid.inpx"
    source.write_bytes(contents)

    with pytest.raises(ValueError, match="Invalid XML in Vissim INPX file") as error:
        vg.vissim_gmns(source)

    assert str(source) in str(error.value)
    assert not (tmp_path / "gmns_output").exists()


def test_vissim_inpx_exports_legacy_geometry_and_empty_connector_lanes(tmp_path):
    sample = (
        Path(__file__).resolve().parents[1]
        / "datasets"
        / "multilane_connect"
        / "vissim.inpx"
    )

    gis = vg.vissim_inpx(sample, tmp_path)

    assert gis is not None
    assert gis["links"]["10008"]["num_lanes"] == 2
    lanes = gis["lanes"]
    assert lanes["10001_1"]["geom"].length > 0
    left = lanes["10008_1"]["geom"]
    right = lanes["10008_2"]["geom"]
    assert left.length > 0 and right.length > 0
    assert not left.equals(right)
    assert (tmp_path / "vissim_inpx_links.csv").is_file()
    assert (tmp_path / "vissim_inpx_lanes.csv").is_file()


@pytest.mark.parametrize(
    "input_extension, output_extension", [("fzp", "geojson"), ("fhz", "csv")]
)
@pytest.mark.parametrize(
    "output_dir",
    [
        pytest.param(None, id="default-subfolder"),
        pytest.param("output/traffic", id="explicit-folder"),
        pytest.param("", id="in-memory"),
    ],
)
def test_vissim_vehicle_record_output_directory(
    tmp_path, monkeypatch, input_extension, output_extension, output_dir
):
    samples = Path(__file__).resolve().parents[1] / "datasets" / "one_intersection"
    source_dir = tmp_path / "records"
    source_dir.mkdir()
    source = source_dir / f"events.v1.{input_extension}"
    with (samples / f"xl_002_001.{input_extension}").open("rb") as sample:
        source.write_bytes(b"".join(islice(sample, 40)))
    monkeypatch.chdir(tmp_path)

    options = {} if output_dir is None else {"output_dir": output_dir}
    input_path = source.relative_to(tmp_path)
    if input_extension == "fzp":
        network = tmp_path / "network.inpx"
        copyfile(samples / "xl_002_001.inpx", network)
        records = vg.vissim_fzp(input_path, network, **options)
    else:
        records = vg.vissim_fhz(input_path, **options)

    assert not records.empty
    destination = source_dir / "output" if output_dir is None else tmp_path / output_dir
    expected = (
        set()
        if output_dir == ""
        else {destination / f"{source.stem}_{input_extension}.{output_extension}"}
    )
    exported = set(tmp_path.rglob("*.csv")) | set(tmp_path.rglob("*.geojson"))
    assert exported == expected
    if output_dir == "":
        assert not (source_dir / "output").exists()


def test_vissim_fzp_projects_from_the_selected_lane_endpoint(tmp_path):
    samples = Path(__file__).resolve().parents[1] / "datasets" / "one_intersection"
    source = tmp_path / "first_vehicle.fzp"
    with (samples / "xl_002_001.fzp").open("rb") as sample:
        source.write_bytes(b"".join(islice(sample, 20)))

    network = samples / "xl_002_001.inpx"
    lane = vg.vissim_inpx(network, output_dir="")["lanes"]["4_1"]["geom"]
    from_start = vg.vissim_fzp(source, network, output_dir="")
    from_end = vg.vissim_fzp(source, network, output_dir="", start_end="end")
    distance = float(from_start.iloc[0]["POS"])
    expected_start = vg.point_on_wkt_link_by_distance(lane, distance)
    expected_end = vg.point_on_wkt_link_by_distance(lane, distance, start_end="end")

    assert from_start.geometry.iloc[0].equals_exact(expected_start, 1e-10)
    assert from_end.geometry.iloc[0].equals_exact(expected_end, 1e-10)
    assert not from_start.geometry.iloc[0].equals(from_end.geometry.iloc[0])
