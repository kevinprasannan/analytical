"""Pure tests for the IRDAI life new-business crawler's xlsx parser (scripts/fetch_irdai_life.py)."""

from __future__ import annotations

import importlib.util
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "fetch_irdai_life", Path(__file__).resolve().parents[1] / "scripts" / "fetch_irdai_life.py"
)
assert _SPEC and _SPEC.loader
fil = importlib.util.module_from_spec(_SPEC)
sys.modules["fetch_irdai_life"] = fil  # @dataclass looks its module up here
_SPEC.loader.exec_module(fil)


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _xlsx(path: Path, grid: list[list[object]]) -> Path:
    rows = []
    for r, row in enumerate(grid, start=1):
        cells = []
        for c, v in enumerate(row):
            if v is None or v == "":
                continue  # sparse, like real files
            ref = f"{_col(c)}{r}"
            if isinstance(v, int | float):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>')
        rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    sheet = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(rows)}</sheetData></worksheet>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


def _grid(premium_header: str) -> list[list[object]]:
    hdr = ["Sl No.", "Insurer", premium_header] + [""] * 6 + ["No. of Policies / Schemes"]
    hdr += [""] * 6 + ["No. of lives covered under Group Schemes"] + [""] * 6 + ["Sum Assured"]
    blk = ["For October,2025", "For October,2026", "Growth in %"]
    blk += ["Up to October,2025", "Up to October,2026", "Growth in %", "Market Share"]
    sub = ["", ""] + blk * 4

    def vals(m: float, y: float) -> list[object]:
        return [m - 1, m, 1.0, y - 1, y, 1.0, 50.0]

    return [
        ["", "New Business Statement of Life Insurers"],
        hdr,
        sub,
        [1, "Alpha Life", *vals(10, 100), *vals(5, 50), *vals(0, 0), *vals(7, 70)],
        ["", "Individual Single Premium", *vals(4, 40), *vals(2, 20), *vals(0, 0), *vals(3, 30)],
        ["", "Group Yearly Renewable Premium", *vals(6, 60), *vals(3, 30), *vals(0, 0)],
        ["", "Grand Total", *vals(10, 100), *vals(5, 50), *vals(0, 0), *vals(7, 70)],
        ["Note: 1", "Figures are provisional"],
    ]


@pytest.mark.parametrize("premium_header", ["First Year Premium", "Premium"])
def test_parse_file_reads_current_year_columns(tmp_path: Path, premium_header: str) -> None:
    path = _xlsx(tmp_path / "f.xlsx", _grid(premium_header))
    rows = fil.parse_file(path, date(2026, 10, 31))

    assert [(r["entity"], r["category"]) for r in rows] == [
        ("Alpha Life", "Total"),
        ("Alpha Life", "Individual Single Premium"),
        ("Alpha Life", "Group Yearly Renewable Premium"),
        ("Grand Total", "Total"),
    ]
    total = rows[0]
    assert total["entity_kind"] == "INSURER"
    # current-year ("…,2026") columns, not the prior-year ones
    assert total["fyp_month"] == 10 and total["fyp_ytd"] == 100
    assert total["fyp_ytd_share_pct"] == 50
    assert total["policies_month"] == 5 and total["policies_ytd"] == 50
    assert total["sum_assured_month"] == 7 and total["sum_assured_ytd"] == 70
    assert rows[2]["sum_assured_month"] is None  # sparse row: missing cells stay None
    assert rows[3]["entity_kind"] == "GRAND_TOTAL"


def test_parse_file_without_english_layout_returns_empty(tmp_path: Path) -> None:
    path = _xlsx(tmp_path / "hi.xlsx", [["क्र सं.", "बीमा कंपनी"], ["1", "x"]])
    assert fil.parse_file(path, date(2026, 10, 31)) == []


def test_as_of_from_url() -> None:
    url = (
        "https://irdai.gov.in/documents/37343/365644/"
        "First+year+premium+of+Life+Insurers+as+at+31.08.2025.xlsx/abc?download=true"
    )
    assert fil.as_of_from_url(url) == date(2025, 8, 31)
