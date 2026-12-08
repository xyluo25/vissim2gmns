INPX to GMNS field mapping
==========================

:func:`~vissim2gmns.vissim_gmns` reads a Vissim INPX network and returns the
GMNS tables as DataFrames. The same table names are used for the CSVs.
In the mapping below, ``@`` marks an XML attribute and ``/`` separates
nested elements. For example, ``link/@no`` is the value of ``no`` on a
``<link>`` element.

Core tables
-----------

.. include:: ../../../README.md
   :parser: myst_parser.sphinx_
   :start-after: <!-- gmns-core-mapping-start -->
   :end-before: <!-- gmns-core-mapping-end -->

Optional tables
---------------

.. include:: ../../../README.md
   :parser: myst_parser.sphinx_
   :start-after: <!-- gmns-optional-mapping-start -->
   :end-before: <!-- gmns-optional-mapping-end -->

Source attributes
-----------------

.. include:: ../../../README.md
   :parser: myst_parser.sphinx_
   :start-after: <!-- gmns-source-fields-start -->
   :end-before: <!-- gmns-source-fields-end -->

See the :ref:`network export example <export-the-network-to-gmns>` and the
`GMNS specification <https://zephyr-data-specs.github.io/GMNS/>`_.
