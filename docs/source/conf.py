'''
##############################################################
# Created Date: Monday, March 3rd 2025
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################
'''

from __future__ import absolute_import
import logging
import os
import sys
from pathlib import Path
import datetime
# import sphinx_rtd_theme

sys.path.insert(0, os.path.abspath('.'))
sys.path.insert(0, os.path.abspath('../../'))
sys.path.insert(1, os.path.abspath('../../vissim2gmns'))

root = Path(__file__).resolve().parents[2]
sys.path = [str(root)] + sys.path

logger = logging.getLogger(__name__)

# Python's default allowed recursion depth is 1000.
sys.setrecursionlimit(5000)

# General information about the project.
project = "vissim2gmns"  # Name of the project to document, e.g. 'utdf2gmns'
author = 'Xiangyong Luo'
copyright = f'2022 - {datetime.datetime.now().year} Xiangyong Luo'
version = "1.6.0"
release = version
language = "en"

source_suffix = {'.rst': 'restructuredtext',
                 ".txt": 'restructuredtext',  # allow .txt files to be processed as rst
                 '.md': 'markdown'}  # allow .md files to be processed as rst, if markdown is installed
source_encoding = "utf-8"
master_doc = "index"
exclude_patterns = ["_build", "requirements.txt"]

autosummary_generate_overwrite = False
# Preserve the API page paths as the documented import paths change.
autosummary_filename_map = {
    "vissim2gmns.vissim_inpx": "vissim2gmns.func_lib.vissim_inpx",
    "vissim2gmns.vissim_fzp": "vissim2gmns.func_lib.vissim_fzp",
    "vissim2gmns.vissim_fhz": "vissim2gmns.func_lib.vissim_fhz",
    "vissim2gmns.cvt_vissim_to_wgs1984": "vissim2gmns.func_lib.cvt_vissim_to_wgs1984",
    "vissim2gmns.create_lane_geometries": (
        "vissim2gmns.func_lib.create_lane_geometries"
    ),
    "vissim2gmns.point_on_wkt_link_by_distance": (
        "vissim2gmns.func_lib.point_on_wkt_line_by_distance"
    ),
}

# -- General configuration -----------------------------------------------
extensions = [
    'sphinx.ext.napoleon',
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.coverage",
    "sphinx.ext.doctest",
    "sphinx.ext.ifconfig",
    "sphinx.ext.intersphinx",
    'sphinx.ext.autosectionlabel',
    'sphinx.ext.viewcode',
    'sphinx.ext.githubpages',
    'sphinx.ext.extlinks',
    'sphinx.ext.todo',
    'sphinx_copybutton',
    'myst_parser',  # for parsing markdown files, must be after sphinx.ext.autodoc to work properly
]

# The name of the Pygments (syntax highlighting) style to use.
pygments_style = "sphinx"
templates_path = ["./_templates/"]

# If true, section author and module author directives will be shown in the
# output. They are ignored by default.
show_authors = True

# -- Options for HTML output ---------------------------------------------
html_theme = "vissim_docs"
html_theme_path = ["_themes"]
html_theme_options = {"navigation_depth": 3}
html_title = "vissim2gmns"
html_short_title = "vissim2gmns"
html_logo = "_static/vissim2gmns-icon.png"
html_favicon = html_logo
html_static_path = ["_static"]
html_css_files = ["docs.css", "docs-content.css"]
html_js_files = [("docs-navigation.js", {"defer": "defer"})]

# Keep browser styling and unsupported web assets out of the EPUB.
epub_css_files = []
epub_exclude_files = [
    ".nojekyll",
    os.path.join("_static", "docs.css"),
    os.path.join("_static", "docs-content.css"),
    os.path.join("_static", "vissim2gmns.ico"),
    os.path.join("_static", "vissim2gmns.pptx"),
]

# Output file base name for HTML help builder.
htmlhelp_basename = "vissim2gmns"
