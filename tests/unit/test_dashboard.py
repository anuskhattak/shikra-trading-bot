"""Unit tests for DashboardPanel (spec012 US1 — T012)."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from src.monitoring.dashboard import DashboardPanel, _MAX_FILTER_LOG
from src.monitoring.models import DashboardState, FilterLogEntry, PositionRow


# ── Helpers ──────────────────────────────────────────────────────────────────

def _make_state(status: str = "RUNNING") -> DashboardState:
    return DashboardState(
        status=status,
        started_at=datetime(2026, 7, 10, 8, 0, 0, tzinfo=timezone.utc),
        balance_usd=10_000.00,
        equity_usd=10_142.50,
        daily_pnl_usd=142.50,
        daily_pnl_pct=1.4,
        current_session="LONDON",
        volatility_regime="NORMAL",
        h4_bias="BULLISH",
        open_positions=[
            PositionRow(
                ticket=102341,
                direction="BUY",
                lot_size=0.02,
                entry_price=2345.50,
                current_price=2349.20,
                pnl_usd=7.40,
                open_since=datetime(2026, 7, 10, 9, 0, 0, tzinfo=timezone.utc),
            )
        ],
        last_signal="BOS BUY @ 2345.50",
        filter_log=[],
        last_updated=datetime(2026, 7, 10, 14, 32, 10, tzinfo=timezone.utc),
    )


def _make_filter_entry(decision: str = "PASS", reason: str = "score ok") -> FilterLogEntry:
    return FilterLogEntry(
        timestamp=datetime.now(timezone.utc),
        decision=decision,
        reason=reason,
    )


def _disabled_panel() -> DashboardPanel:
    return DashboardPanel({"monitoring": {"dashboard_enabled": False}})


def _enabled_panel() -> DashboardPanel:
    return DashboardPanel({"monitoring": {"dashboard_enabled": True}})


# ── T012-1: Disabled dashboard is fully no-op ────────────────────────────────

def test_disabled_start_is_noop():
    panel = _disabled_panel()
    panel.start()   # must not raise, must not create _live


def test_disabled_update_is_noop():
    panel = _disabled_panel()
    panel.update(_make_state())
    assert panel._state is None


def test_disabled_log_filter_is_noop():
    panel = _disabled_panel()
    panel.log_filter(_make_filter_entry())
    assert panel._filter_log == []


def test_disabled_stop_is_noop():
    panel = _disabled_panel()
    panel.stop()    # must not raise even if never started


# ── T012-2: update() stores latest state ─────────────────────────────────────

def test_update_stores_state():
    with patch("src.monitoring.dashboard.Live"):
        panel = _enabled_panel()
        state = _make_state()
        panel.update(state)
        assert panel._state is state


def test_update_overwrites_previous_state():
    with patch("src.monitoring.dashboard.Live"):
        panel = _enabled_panel()
        panel.update(_make_state("RUNNING"))
        panel.update(_make_state("HALTED"))
        assert panel._state.status == "HALTED"  # type: ignore[union-attr]


# ── T012-3: log_filter() rolling cap ────────────────────────────────────────

def test_log_filter_appends_entry():
    panel = _enabled_panel()
    entry = _make_filter_entry()
    panel.log_filter(entry)
    assert len(panel._filter_log) == 1
    assert panel._filter_log[0] is entry


def test_log_filter_caps_at_max():
    panel = _enabled_panel()
    for i in range(_MAX_FILTER_LOG + 2):
        panel.log_filter(_make_filter_entry(reason=f"reason {i}"))
    assert len(panel._filter_log) == _MAX_FILTER_LOG


def test_log_filter_keeps_most_recent():
    panel = _enabled_panel()
    reasons = [f"reason {i}" for i in range(_MAX_FILTER_LOG + 2)]
    for r in reasons:
        panel.log_filter(_make_filter_entry(reason=r))
    kept_reasons = [e.reason for e in panel._filter_log]
    # last _MAX_FILTER_LOG entries kept
    assert kept_reasons == reasons[-_MAX_FILTER_LOG:]


# ── T012-4: start()/stop() lifecycle ────────────────────────────────────────

def test_start_creates_live(monkeypatch):
    mock_live_cls = MagicMock()
    monkeypatch.setattr("src.monitoring.dashboard.Live", mock_live_cls)
    panel = _enabled_panel()
    panel.start()
    mock_live_cls.assert_called_once()
    mock_live_cls.return_value.start.assert_called_once_with(refresh=True)


def test_stop_calls_live_stop(monkeypatch):
    mock_live_cls = MagicMock()
    monkeypatch.setattr("src.monitoring.dashboard.Live", mock_live_cls)
    panel = _enabled_panel()
    panel.start()
    panel.stop()
    mock_live_cls.return_value.stop.assert_called_once()
    assert panel._live is None


def test_stop_before_start_does_not_raise():
    panel = _enabled_panel()
    panel.stop()   # _live is None — must be safe


def test_double_stop_does_not_raise(monkeypatch):
    monkeypatch.setattr("src.monitoring.dashboard.Live", MagicMock())
    panel = _enabled_panel()
    panel.start()
    panel.stop()
    panel.stop()   # second stop — _live already None


# ── T012-5: Degraded mode for narrow terminal ────────────────────────────────

def test_render_degraded_for_narrow_terminal():
    panel = _enabled_panel()
    panel._state = _make_state()
    # Mock console.width to < 80
    panel._console = MagicMock()
    panel._console.width = 60
    result = panel._render()
    # _render_degraded returns a rich.Text — check as string
    result_str = str(result)
    assert "RUNNING" in result_str
    assert "Bal" in result_str


def test_render_full_for_wide_terminal():
    from rich.panel import Panel
    panel = _enabled_panel()
    panel._state = _make_state()
    panel._console = MagicMock()
    panel._console.width = 120
    result = panel._render()
    assert isinstance(result, Panel)


def test_render_degraded_with_no_state():
    panel = _enabled_panel()
    panel._console = MagicMock()
    panel._console.width = 60
    # _state is None
    result = str(panel._render())
    assert "Shikra" in result or "starting" in result.lower()


def test_render_full_with_no_state():
    from rich.panel import Panel
    panel = _enabled_panel()
    panel._console = MagicMock()
    panel._console.width = 120
    result = panel._render()
    assert isinstance(result, Panel)


# ── T012-6: Thread-safety smoke test ────────────────────────────────────────

def test_concurrent_update_and_log_filter_does_not_raise():
    """Smoke test: concurrent access must not raise due to missing locks."""
    import threading
    panel = _enabled_panel()
    state = _make_state()
    errors: list[Exception] = []

    def do_updates():
        try:
            for _ in range(50):
                panel.update(state)
        except Exception as e:
            errors.append(e)

    def do_log_filters():
        try:
            for i in range(50):
                panel.log_filter(_make_filter_entry(reason=f"r{i}"))
        except Exception as e:
            errors.append(e)

    threads = [
        threading.Thread(target=do_updates),
        threading.Thread(target=do_log_filters),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == [], f"Thread errors: {errors}"
    assert len(panel._filter_log) <= _MAX_FILTER_LOG
