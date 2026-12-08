=============
API reference
=============

.. currentmodule:: vissim2gmns

.. _function-library:

Conversion functions
--------------------

Import the conversion functions directly from ``vissim2gmns``.
See the :doc:`INPX to GMNS field mapping <inpx_gmns_mapping>` for the fields
and optional tables produced by :func:`vissim_gmns`.

.. autosummary::
   :toctree: api/

   vissim_gmns
   vissim_inpx
   vissim_fzp
   vissim_fhz

Read INPX records
-----------------

Use :func:`extract_inpx_data` to inspect the records and attributes in an INPX
network as a dictionary.

.. autosummary::
   :toctree: api/

   extract_inpx_data

Geometry helpers
----------------

Use these functions to reproject coordinates, derive lane lines, or locate a
point along a link.

.. autosummary::

   cvt_vissim_to_wgs1984
   create_lane_geometries
   point_on_wkt_link_by_distance

.. toctree::
   :hidden:

   api/vissim2gmns.func_lib.cvt_vissim_to_wgs1984
   api/vissim2gmns.func_lib.create_lane_geometries
   api/vissim2gmns.func_lib.point_on_wkt_line_by_distance
