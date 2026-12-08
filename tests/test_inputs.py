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
