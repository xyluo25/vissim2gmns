Quick start
===========

Start with :doc:`installation <_installation>`, then choose a conversion based on
the files you have and the output you need.

.. _quick-python-example:
.. _prepare-your-input-file:

Choose your input
-----------------

Run these examples from the repository root with the `bundled intersection files`_,
or replace the sample paths with your own. Use the matching network for an FZP
vehicle record.

.. list-table::
   :header-rows: 1
   :widths: 22 34 44

   * - Input
     - Contents
     - Available output
   * - ``.inpx``
     - Vissim network
     - GMNS CSV tables or GIS layers
   * - ``.fzp`` + ``.inpx``
     - Vehicle positions and their network
     - GeoJSON, CSV, or shapefile
   * - ``.fhz``
     - Vehicle entry records
     - CSV

.. _bundled intersection files: https://github.com/xyluo25/vissim2gmns/tree/main/datasets/one_intersection

.. _export-the-network-to-gmns:
.. _automatically-convert-inpx-fzp-fhz-to-gmns-format:

Export a GMNS network
---------------------

Use :func:`~vissim2gmns.vissim_gmns` to write a General Modeling Network
Specification (GMNS) network. The export includes ``node.csv``, ``link.csv``,
``lane.csv``, ``movement.csv``, and ``config.csv``. Signal, location, zone,
segment, and vehicle use tables are included when the source provides the
corresponding data.

.. code-block:: python

   import vissim2gmns as vg

   inpx_file = "datasets/one_intersection/xl_002_001.inpx"
   tables = vg.vissim_gmns(inpx_file, inc_fields=True)
   print(tables["link"].head())

``inc_fields=True`` appends Vissim source attributes after the standard GMNS
columns. The standard fields use the available INPX values in either mode.

``config.csv`` records the coordinate system. The exporter uses WGS 84
(EPSG:4326) when the network has usable map reference points. Otherwise
the coordinates stay in the local Vissim system. Choose an empty output
directory when rerunning an export because existing GMNS CSVs are protected.

See the :doc:`INPX to GMNS field mapping <inpx_gmns_mapping>` for column
sources and the conditions that produce each optional table.

.. _convert-single-file-inpx-to-csv-geojson-and-shp-files:

Create GIS layers for a network
-------------------------------

:func:`~vissim2gmns.vissim_inpx` exports separate link and lane CSVs by default.
Enable ``save_geojson=True`` for GeoJSON or ``save_shp=True`` for shapefiles.

.. code-block:: python

   import vissim2gmns as vg

   inpx_file = "datasets/one_intersection/xl_002_001.inpx"
   vg.vissim_inpx(
       inpx_file, output_dir="gis_output", save_csv=False, save_geojson=True
   )

This example writes GeoJSON layers only. The ``save_csv`` option controls CSV output.

Create lane centerlines
-----------------------

.. include:: ../../../README.md
   :parser: myst_parser.sphinx_
   :start-after: <!-- lane-geometry-example-start -->
   :end-before: <!-- lane-geometry-example-end -->

See :func:`~vissim2gmns.create_lane_geometries` for argument details.

.. _convert-single-file-fzp-to-csv-geojson-and-shp-files:

Map vehicle trajectories
------------------------

:func:`~vissim2gmns.vissim_fzp` projects FZP vehicle positions onto the
lanes of the matching INPX network. GeoJSON is the default output. To export
CSV instead, set ``isCsv=True`` and ``isGeojson=False``.

.. code-block:: python

   import vissim2gmns as vg

   inpx_file = "datasets/one_intersection/xl_002_001.inpx"
   fzp_file = "datasets/one_intersection/xl_002_001.fzp"
   trajectories = vg.vissim_fzp(fzp_file, inpx_file, output_dir="gis_output")

If the recorded distances are measured from the end of each lane, pass
``start_end="end"``.

.. _convert-single-file-fhz-to-csv-file:

Export vehicle inflow
---------------------

:func:`~vissim2gmns.vissim_fhz` writes vehicle entry records to a CSV and
returns a pandas DataFrame.

.. code-block:: python

   import vissim2gmns as vg

   fhz_file = "datasets/one_intersection/xl_002_001.fhz"
   entries = vg.vissim_fhz(fhz_file)

Control output files
--------------------

With ``output_dir`` omitted, :func:`~vissim2gmns.vissim_gmns` writes to a
``gmns_output`` subfolder of the INPX file's directory. The other file
converters write to an ``output`` subfolder of their primary input file's
directory. Pass ``output_dir`` to choose a different directory or
``output_dir=""`` to keep the returned data in memory.

See the :doc:`API reference <api_reference>` for all export options.
