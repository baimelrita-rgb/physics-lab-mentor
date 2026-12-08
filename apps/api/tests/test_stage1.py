"""Import of the labeled recordings (CSV with BOM, a fixed schema)."""
import json

import pytest

from lab import content
from lab.ingest import SchemaError, load_csv

CSV = content.DATA / "TLM_Rita_Labeled_Errors.csv"


# ---------- import ----------
def test_import_schema_and_counts():
    ds = load_csv(CSV)
    assert set(ds.recordings) == {"E01", "E02", "E03", "E04"}
    assert all(len(r.samples) == 40 for r in ds.recordings.values())
    assert len(ds.sha256) == 64


def test_empty_cell_is_none_not_zero(recs):
    s = recs["E01"].samples[15]
    assert s.values["i_v_rms_a"] is None
    assert s.flags["i_v_quality"] == "missing"


def test_rejects_other_schema(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_bytes(b"\xef\xbb\xbfa,b\n1,2\n")
    with pytest.raises(SchemaError):
        load_csv(p)


def test_rejects_missing_bom(tmp_path):
    p = tmp_path / "nobom.csv"
    p.write_bytes(CSV.read_bytes()[3:])
    with pytest.raises(SchemaError):
        load_csv(p)
