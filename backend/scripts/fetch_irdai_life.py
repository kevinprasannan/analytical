"""Crawl IRDAI's "Monthly Business Figures — Life" and write a tidy CSV.

Owner 2026-11-25 — "Insurance & Through basic web crawler can we put some real data" → IRDAI
industry data, "its master data for pull up and fill". Standard library only (no openpyxl: an
``.xlsx`` is a zip of XML, read directly), same convention as ``scripts/fetch_gold.py``.

    python scripts/fetch_irdai_life.py [--out-dir data/insurance] [--max-pages 20]

What it does:

1. Walks the paginated IRDAI document list (``https://irdai.gov.in/life?...cur=N``) and collects
   every "First year premium of Life Insurers as at DD.MM.YYYY" ``.xlsx`` link.
2. Downloads each one into ``<out-dir>/raw/`` (already-downloaded files are reused — re-running
   only fetches new months).
3. Parses the English sheet: per insurer (plus *Private Total* / *Grand Total*) and per category
   (Total, Individual Single Premium, Individual Non-Single Premium, Group Single Premium, Group
   Non-Single Premium, Group Yearly Renewable Premium) the **current-year** month and
   financial-year-to-date figures for First Year Premium, No. of Policies / Schemes, No. of lives
   (group) and Sum Assured, plus the FYP market share.
4. Writes ``<out-dir>/irdai_life_fyp.csv`` — load it with ``python -m app.insurance.loader load``.

Scope / known gaps: only the ``.xlsx`` era (≈2020 → now). IRDAI's older files are legacy ``.xls``
(binary BIFF) or PDF — reading those needs a new dependency (``xlrd``) or PDF parsing, not done.
Premium and Sum Assured are in **₹ crore** as published; counts are plain numbers.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_P = "_com_irdai_document_media_IRDAIDocumentMediaPortlet"
LIST_URL = (
    "https://irdai.gov.in/life?p_p_id=com_irdai_document_media_IRDAIDocumentMediaPortlet"
    f"&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view&{_P}_cur={{cur}}&{_P}_delta=60"
)
_LINK_RE = re.compile(r'href="(https://irdai\.gov\.in/documents/[^"]+?\.xlsx[^"]*)"', re.I)
_DATE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

CATEGORIES = (
    "Individual Single Premium",
    "Individual Non-Single Premium",
    "Group Single Premium",
    "Group Non-Single Premium",
    "Group Yearly Renewable Premium",
)
METRICS = (  # (key, substring of the group header in row "Sl No. | Insurer | ...") — first match
    ("policies", "policies"),
    ("lives", "lives"),
    ("sum_assured", "sum assured"),
    ("fyp", "premium"),  # "First Year Premium" — some 2022-23 files say just "Premium"
)
CSV_FIELDS = (
    "as_of",
    "entity",
    "entity_kind",
    "category",
    "fyp_month",
    "fyp_ytd",
    "fyp_ytd_share_pct",
    "policies_month",
    "policies_ytd",
    "lives_month",
    "lives_ytd",
    "sum_assured_month",
    "sum_assured_ytd",
    "source_file",
)


# --------------------------------------------------------------------------- crawl


def _get(url: str, *, timeout: int = 60, tries: int = 3) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception:  # network blip — back off and retry
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("unreachable")


def list_links(max_pages: int) -> list[str]:
    """Every distinct "First year premium … .xlsx" link across the paginated list."""
    seen: dict[str, None] = {}
    for cur in range(1, max_pages + 1):
        page = _get(LIST_URL.format(cur=cur)).decode("utf-8", "replace")
        new = 0
        for raw in _LINK_RE.findall(page):
            url = html.unescape(raw)
            title = urllib.parse.unquote_plus(url.split("/documents/")[1]).lower()
            if "first year premium" not in title or url in seen:
                continue
            seen[url] = None
            new += 1
        print(f"  list page {cur}: +{new} files", file=sys.stderr)
        if new == 0:  # past the last page the portal just repeats the last one
            break
    return list(seen)


def as_of_from_url(url: str) -> date | None:
    name = urllib.parse.unquote_plus(url.split("/documents/")[1].split("/")[2])
    m = _DATE_RE.search(name)
    if not m:
        return None
    d, mo, y = map(int, m.groups())
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def download(url: str, raw_dir: Path, as_of: date) -> Path:
    key = hashlib.sha1(url.split("?")[0].encode()).hexdigest()[:10]
    path = raw_dir / f"{as_of.isoformat()}__{key}.xlsx"
    if not path.exists() or path.stat().st_size == 0:
        path.write_bytes(_get(url))
        time.sleep(0.5)  # be polite to a government site
    return path


# --------------------------------------------------------------------------- xlsx parse


def _col_index(ref: str) -> int:
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def read_sheets(path: Path) -> list[list[list[str]]]:
    """Every worksheet as a dense row × column grid of strings (cells placed by their ref)."""
    with zipfile.ZipFile(path) as z:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{_NS}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{_NS}t")))
        sheets = []
        names = sorted(
            (n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
            key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)),
        )
        for name in names:
            grid: list[list[str]] = []
            for row in ET.fromstring(z.read(name)).iter(f"{_NS}row"):
                cells: dict[int, str] = {}
                for c in row.findall(f"{_NS}c"):
                    v = c.find(f"{_NS}v")
                    if v is not None and v.text is not None:
                        val = shared[int(v.text)] if c.get("t") == "s" else v.text
                    else:
                        isel = c.find(f"{_NS}is")
                        val = (
                            "".join(t.text or "" for t in isel.iter(f"{_NS}t"))
                            if isel is not None
                            else ""
                        )
                    cells[_col_index(c.get("r", "A"))] = val.strip()
                width = max(cells, default=-1) + 1
                grid.append([cells.get(i, "") for i in range(width)])
            sheets.append(grid)
    return sheets


def _num(s: str) -> float | None:
    s = s.replace(",", "").strip()
    if s in ("", "-", "--", "NA", "N.A."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class _Layout:
    header_row: int  # the "For <Month>,<year>" row
    entity_col: int
    cols: dict[str, int]  # csv field -> column index


def _find_layout(grid: list[list[str]], year: int) -> _Layout | None:
    for r, row in enumerate(grid[:15]):
        low = [c.lower() for c in row]
        if not any(c == "insurer" or c.startswith("insurer") for c in low):
            continue
        if r + 1 >= len(grid):
            return None
        entity_col = next(i for i, c in enumerate(low) if c.startswith("insurer"))
        groups = [(i, c) for i, c in enumerate(low) if c and i > entity_col]
        sub = [c.lower() for c in grid[r + 1]]
        cols: dict[str, int] = {}
        for gi, (start, gname) in enumerate(groups):
            end = groups[gi + 1][0] if gi + 1 < len(groups) else max(len(sub), start + 7)
            metric = next((k for k, needle in METRICS if needle in gname), None)
            if metric is None:
                continue
            for c in range(start, min(end, len(sub))):
                lab = _norm(sub[c])
                if str(year) in lab and lab.startswith("for"):
                    cols[f"{metric}_month"] = c
                elif str(year) in lab and lab.startswith("up to"):
                    cols[f"{metric}_ytd"] = c
                elif metric == "fyp" and "market share" in lab:
                    cols["fyp_ytd_share_pct"] = c
        if "fyp_month" in cols and "fyp_ytd" in cols:
            return _Layout(header_row=r + 1, entity_col=entity_col, cols=cols)
    return None


def _category_of(label: str) -> str | None:
    low = label.lower().replace("-", " ").replace("  ", " ")
    for cat in CATEGORIES:
        if cat.lower().replace("-", " ") in low:
            return cat
    # older files spell it "Individual Non Single" / "Non-Single" variations — handled above;
    # "Group Yearly Renewable" sometimes lacks "Premium"
    if "yearly renewable" in low:
        return "Group Yearly Renewable Premium"
    return None


def parse_file(path: Path, as_of: date) -> list[dict[str, object]]:
    """Rows for one monthly file, or [] when no English sheet with the expected layout exists."""
    for grid in read_sheets(path):
        lay = _find_layout(grid, as_of.year)
        if lay is None:
            continue
        out: list[dict[str, object]] = []
        entity: str | None = None
        for row in grid[lay.header_row + 1 :]:
            label = _norm(row[lay.entity_col]) if lay.entity_col < len(row) else ""
            first = _norm(row[0]) if row else ""
            if first.lower().startswith("note") or label.lower().startswith("note"):
                break
            if not label:
                continue
            cat = _category_of(label)
            if cat is None:  # a new entity: an insurer, "Private Total" or "Grand Total"
                entity = label
                cat = "Total"
            elif entity is None:
                continue
            low = entity.lower()
            kind = (
                "GRAND_TOTAL"
                if "grand total" in low
                else "PRIVATE_TOTAL" if "private total" in low else "INSURER"
            )
            rec: dict[str, object] = {
                "as_of": as_of.isoformat(),
                "entity": entity,
                "entity_kind": kind,
                "category": cat,
                "source_file": path.name,
            }
            for field, c in lay.cols.items():
                rec[field] = _num(row[c]) if c < len(row) else None
            if rec.get("fyp_month") is None and rec.get("fyp_ytd") is None:
                continue  # a stray text row, not data
            out.append(rec)
        if out:
            return out
    return []


# --------------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out-dir", default="data/insurance")
    ap.add_argument("--max-pages", type=int, default=20)
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    print("listing IRDAI monthly business figures (life)…", file=sys.stderr)
    links = list_links(args.max_pages)
    by_date: dict[date, list[str]] = {}
    for url in links:
        d = as_of_from_url(url)
        if d is not None:
            by_date.setdefault(d, []).append(url)
    print(f"  {len(links)} xlsx links, {len(by_date)} distinct months", file=sys.stderr)

    rows: list[dict[str, object]] = []
    skipped: list[str] = []
    for d in sorted(by_date):
        # several uploads per month (Hindi / English / re-issued versions): prefer an
        # "English" one, else the newest-looking URL; first that parses wins
        cands = sorted(by_date[d], key=lambda u: ("english" not in u.lower(), u), reverse=False)
        got: list[dict[str, object]] = []
        for url in cands:
            try:
                got = parse_file(download(url, raw_dir, d), d)
            except (zipfile.BadZipFile, ET.ParseError, OSError) as exc:
                print(f"  {d}: unreadable {exc.__class__.__name__}", file=sys.stderr)
                continue
            if got:
                break
        if got:
            rows.extend(got)
            print(f"  {d}: {len(got)} rows", file=sys.stderr)
        else:
            skipped.append(d.isoformat())

    out = out_dir / "irdai_life_fyp.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in CSV_FIELDS})
    months = len({r["as_of"] for r in rows})
    print(f"wrote {out} — {len(rows)} rows, {months} months", file=sys.stderr)
    if skipped:
        print(f"no parsable English sheet for: {', '.join(skipped)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
