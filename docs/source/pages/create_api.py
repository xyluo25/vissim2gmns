'''
##############################################################
# Created Date: Monday, March 24th 2025
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################
'''

from __future__ import absolute_import

from pathlib import Path
import sys

source_dir = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(source_dir))

from conf import autosummary_filename_map  # noqa: E402
from vissim2gmns import __all__ as public_functions  # noqa: E402

api_file_stems = {f"vissim2gmns.{name}": f"vissim2gmns.{name}" for name in public_functions}
api_file_stems.update(autosummary_filename_map)

api_folder = source_dir / "pages" / "api"
for qualified_name, file_stem in api_file_stems.items():
    module, function = qualified_name.rsplit(".", 1)
    title = qualified_name.replace("_", "\\_")
    underline = "=" * len(title)

    with (api_folder / f"{file_stem}.rst").open("w", encoding="utf-8") as stub:
        stub.write(f"{title}\n{underline}\n\n")
        stub.write(f".. currentmodule:: {module}\n\n")
        if file_stem != qualified_name:
            stub.write(f'.. raw:: html\n\n   <span id="{file_stem}"></span>\n\n')
        stub.write(f".. autofunction:: {function}\n")

print(f"Updated {len(api_file_stems)} API documentation pages.")
