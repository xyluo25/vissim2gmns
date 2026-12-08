# -*- coding:utf-8 -*-
##############################################################
# Created Date: Sunday, February 18th 2024
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################

from __future__ import absolute_import

from pathlib import Path

from shapely.lib import intersection
import vissim2gmns as vg


if __name__ == "__main__":
    datasets = Path(__file__).resolve().parent / "datasets"

    folders = [
        datasets / "one_intersection",
        datasets / "aveiro_port_net",
        datasets / "example",
        datasets / "leftist_conflictarea",
        datasets / "multilane_connect",
        ]

    for folder in folders:
        inpx_file = folder / "vissim.inpx"

        vg.vissim_inpx(inpx_file, output_dir=None, save_csv=True, save_geojson=False, save_shp=False)
        # vg.vissim_fzp(
        #     intersection / "xl_002_001.fzp",
        #     inpx_file,
        #     output_dir=None,
        #     isCsv=True,
        #     isShp=True,
        # )
        # vg.vissim_fhz(intersection / "xl_002_001.fhz", output_dir=None)

        vg.vissim_gmns(inpx_file, output_dir=None)
