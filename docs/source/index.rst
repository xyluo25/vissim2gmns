.. rst-class:: docs-home

Vissim data for GMNS and GIS
============================

.. container:: docs-hero-copy

   Convert PTV Vissim networks, trajectories, and vehicle inflows with Python.

   .. container:: docs-hero-actions

      :doc:`Quick start <pages/quick_start>` :doc:`Installation <pages/_installation>`

.. figure:: _static/intersection-preview.png
   :figclass: docs-hero-figure
   :alt: Link centerlines and turn connectors at the bundled four-way intersection.

   Bundled intersection sample

.. only:: builder_html or builder_dirhtml or builder_singlehtml

   .. container:: docs-project-badges

      .. include:: ../../README.md
         :parser: myst_parser.sphinx_
         :start-after: <!-- project-badges-start -->
         :end-before: <!-- project-badges-end -->

Choose a conversion
-------------------

.. container:: docs-workflows

   .. container:: docs-workflow

      ``.inpx``

      :ref:`GMNS network <export-the-network-to-gmns>`

      Export nodes, links, lanes, and movements as CSV tables.

   .. container:: docs-workflow

      ``.inpx``

      :ref:`Network layers <convert-single-file-inpx-to-csv-geojson-and-shp-files>`

      Open road links and lanes in GIS as GeoJSON or shapefiles.

   .. container:: docs-workflow

      ``.fzp`` + ``.inpx``

      :ref:`Vehicle trajectories <convert-single-file-fzp-to-csv-geojson-and-shp-files>`

      Map vehicle positions from simulation records.

   .. container:: docs-workflow

      ``.fhz``

      :ref:`Vehicle inflow <convert-single-file-fhz-to-csv-file>`

      Turn vehicle entry records into a CSV table.

Try the sample network
----------------------

:download:`Download the INPX sample <../../datasets/one_intersection/xl_002_001.inpx>`
and run this example from the directory containing the file.

.. code-block:: python

   import vissim2gmns as vg

   tables = vg.vissim_gmns(
       "xl_002_001.inpx",
       output_dir="gmns_output",
   )
   print(tables["link"].head())

See the :doc:`API reference <pages/api_reference>` for function arguments,
return values, and format options.

.. toctree::
   :maxdepth: 3
   :hidden:
   :caption: Documentation

   Overview <self>
   pages/_installation
   pages/quick_start
   pages/inpx_gmns_mapping
   pages/api_reference
   pages/support
