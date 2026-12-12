"""Read a Parquet file in a clean child process.

The ``mal_abm_state`` module links its own Arrow (Homebrew), and loading pyarrow into the same
process as the module makes reading Parquet fail (ArrowKeyError). The child runs with ``-I`` so
that nothing of the caller's environment or working directory is imported.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

_CODE = ("import json,sys,pyarrow.parquet as pq;t=pq.read_table(sys.argv[1]);"
         "print(json.dumps({'columns':t.schema.names,'rows':t.to_pylist()}))")


def _read(path: str | Path) -> dict[str, Any]:
    out = subprocess.run([sys.executable, "-I", "-c", _CODE, str(path)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def read_parquet_clean(path: str | Path) -> list[dict]:
    """The rows of a Parquet file, as a list of dicts, read in a child process."""
    return _read(path)["rows"]


def read_parquet_clean_frame(path: str | Path):
    """The same table as a pandas DataFrame. Unlike the rows, it keeps the columns of an empty table."""
    import pandas as pd

    data = _read(path)
    return pd.DataFrame(data["rows"], columns=data["columns"])
