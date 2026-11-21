"""Session VWAP weighting math (owner — "vwap", docs/05 §10.12).

`services._vwap_from_rows` is the pure arithmetic core of `services._session_vwap`
(itself DB- and session-time-coupled, so not unit-testable directly) — pulled out
specifically so this weighting can be verified without a database.
"""

from __future__ import annotations

import pytest

from app.api.services import _vwap_from_rows


def test_single_row_vwap_is_its_own_typical_price():
    # typical price = (H+L+C)/3 = (110+90+100)/3 = 100
    assert _vwap_from_rows([(110.0, 90.0, 100.0, 500.0)]) == pytest.approx(100.0)


def test_weights_by_volume_not_a_plain_average():
    # bar A: typical 100, volume 100 ; bar B: typical 200, volume 300
    # plain average would be 150; volume-weighted should pull toward B (200)
    rows = [(100.0, 100.0, 100.0, 100.0), (200.0, 200.0, 200.0, 300.0)]
    v = _vwap_from_rows(rows)
    expected = (100.0 * 100.0 + 200.0 * 300.0) / (100.0 + 300.0)
    assert v == pytest.approx(expected)
    assert v > 150.0  # confirms it actually weighted toward the higher-volume bar


def test_zero_volume_row_is_skipped_not_zero_weighted():
    # a zero-volume row must not drag the average toward its price (100) at all
    rows = [(100.0, 100.0, 100.0, 0.0), (200.0, 200.0, 200.0, 50.0)]
    assert _vwap_from_rows(rows) == pytest.approx(200.0)


def test_negative_volume_row_is_skipped_too():
    rows = [(100.0, 100.0, 100.0, -5.0), (200.0, 200.0, 200.0, 50.0)]
    assert _vwap_from_rows(rows) == pytest.approx(200.0)


def test_no_rows_is_none():
    assert _vwap_from_rows([]) is None


def test_all_zero_volume_is_none():
    assert _vwap_from_rows([(100.0, 100.0, 100.0, 0.0), (200.0, 200.0, 200.0, 0.0)]) is None
