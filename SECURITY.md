# VISSIM2GMNS Security Policy

This policy covers the VISSIM2GMNS Python package and the GMNS data-loading,
plotting, and interactive map exports maintained in this repository.

## Reporting a vulnerability

Report suspected vulnerabilities privately to
[VISSIM2GMNS maintainer Xiangyong Luo](mailto:luoxiangyong01@gmail.com).
Include the information that will help the maintainers review your report.

- The affected VISSIM2GMNS release or Git commit, Python version, and operating
  system.
- The affected function or workflow and the potential impact.
- A short description of how to reproduce the issue and a small, sanitized
  example when available.

Keep vulnerability details private while the maintainers review the report
and coordinate any fix and disclosure. For ordinary bugs, usage questions,
and feature requests, see the [contributing guide](CONTRIBUTING.md#report-a-problem-or-request-support).

## Releases and exported maps

Keep VISSIM2GMNS and its dependencies current. See the
[VISSIM2GMNS release history](https://pypi.org/project/VISSIM2GMNS/#history) for
published versions.

Interactive Kepler.gl HTML exports can embed attributes and geometry from the
input CSVs. Review the exported data before sharing a map.
