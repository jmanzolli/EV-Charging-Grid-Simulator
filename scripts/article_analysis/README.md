# Article notebook support

`presentation.py` translates display labels, tables and printed text into English while
preserving the legacy CSV schema used by the scientific calculations and figure scripts.
It does not change model inputs, weights, objectives, constraints or saved data values.
The English notebooks import it after locating the repository root.

`notebook_path_map.json` lists the original root-level notebook paths and their preserved
conference/exploratory locations. The current article workflow is documented in
[`notebooks/article/README.md`](../../notebooks/article/README.md).

`validation_report.json` records a full raw-workbook execution of notebooks 01–04 in an
isolated folder, and execution of notebook 05 using existing candidate-fit caches. The
15/30/60-minute summary values reproduced the existing cost, energy and peak results.
This execution is a workflow regression check, not an independent scientific validation
sample. The source workbook and generated model artifacts remain unversioned.
