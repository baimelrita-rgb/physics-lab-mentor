"""Import synthetic recordings (Brain 3 · import rules).

- A file must match exactly one format of brain 2 (content/brains/formats), column for column;
  any other schema is rejected. The format says which columns are values, flags and teacher data.
- An empty cell is kept as None. Missing values are never filled or interpolated.
- speed_sample_utc is kept as-is; the age of a reading is computed at read time.
- teacher_* columns go to the answer key side; student_hypothesis to the test set.
- The source file is kept unchanged and identified by its sha256.
"""
from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# The columns of a file come from brain 2 (content/brains/formats/*.yaml), not from code (docs/23, stage 1).
FORMATS_DIR = Path(__file__).resolve().parents[3] / "content" / "brains" / "formats"


def formats() -> dict[str, dict]:
    import yaml
    out = {}
    for p in sorted(FORMATS_DIR.glob("*.yaml")):
        f = yaml.safe_load(p.read_text(encoding="utf-8"))
        out[f["id"]] = f
    return out


def format_of(fieldnames: list[str] | None) -> dict | None:
    """The one format whose columns match the file exactly, in order."""
    hits = [f for f in formats().values() if f["fields"] == fieldnames]
    return hits[0] if len(hits) == 1 else None


class SchemaError(ValueError):
    pass


@dataclass
class Sample:
    t: int                      # seconds from run start (sample_index, 1 s spacing)
    timestamp: datetime
    values: dict[str, float | None]
    flags: dict[str, str | None]


@dataclass
class Recording:
    run_id: str
    station_id: str
    data_origin: str
    samples: list[Sample]
    # Behind the wall: never exposed through the student API.
    teacher_rows: list[dict[str, str | None]] = field(repr=False)
    student_hypotheses: list[tuple[int, str]] = field(repr=False)

    @property
    def duration(self) -> int:
        return self.samples[-1].t


@dataclass
class Dataset:
    source: str
    sha256: str
    recordings: dict[str, Recording]


def _parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def load_csv(path: str | Path) -> Dataset:
    raw = Path(path).read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(text.splitlines())
    fmt = format_of(reader.fieldnames)
    if fmt is None:
        raise SchemaError(f"{path}: unexpected schema {reader.fieldnames}")
    if fmt.get("require_bom") and not has_bom:
        raise SchemaError(f"{path}: expected UTF-8 with BOM")
    numeric, text_signal = fmt["numeric"], fmt.get("text_signal", [])
    teacher_cols = [c for c in fmt["fields"] if c.startswith(fmt.get("teacher_prefix", "\0"))]
    c_run, c_time, c_ts = fmt["run"], fmt["time"], fmt["timestamp"]
    c_hyp = fmt.get("student_hypothesis")

    by_run: dict[str, list[dict[str, str]]] = {}
    for row in reader:
        by_run.setdefault(row[c_run], []).append(row)

    recordings = {}
    for run_id, rows in by_run.items():
        rows.sort(key=lambda r: int(r[c_time]))
        samples, teacher, hyps = [], [], []
        for r in rows:
            t = int(r[c_time])
            values = {k: (float(r[k]) if r[k] != "" else None) for k in numeric}
            flags = {k: (r[k] or None) for k in text_signal}
            samples.append(Sample(t, _parse_time(r[c_ts]), values, flags))
            teacher.append({"t": t, **{k: (r[k] or None) for k in teacher_cols}})
            if c_hyp and r[c_hyp]:
                hyps.append((t, r[c_hyp]))
        first = rows[0]
        recordings[run_id] = Recording(
            run_id, first[fmt["station"]], first[fmt["origin"]], samples, teacher, hyps
        )
    return Dataset(str(path), hashlib.sha256(raw).hexdigest(), recordings)


def load_all(data_dir: str | Path) -> dict[str, Recording]:
    out: dict[str, Recording] = {}
    for p in sorted(Path(data_dir).glob("*.csv")):
        out.update(load_csv(p).recordings)
    return out


def resolve(recordings: dict[str, Recording], name: str) -> Recording | None:
    """A recording by run id, or "A+B": runs played one after the other on one time axis
    (used by EX-05, which compares two full runs)."""
    parts = name.split("+")
    if any(p not in recordings for p in parts):
        return None
    if len(parts) == 1:
        return recordings[name]
    samples, teacher, hyps, offset = [], [], [], 0
    for p in parts:
        r = recordings[p]
        for smp in r.samples:
            samples.append(Sample(smp.t + offset, smp.timestamp, smp.values, smp.flags))
        teacher += [{**row, "t": row["t"] + offset, "run": p} for row in r.teacher_rows]
        hyps += [(t + offset, h) for t, h in r.student_hypotheses]
        offset += len(r.samples)
    first = recordings[parts[0]]
    return Recording(name, first.station_id, first.data_origin, samples, teacher, hyps)
