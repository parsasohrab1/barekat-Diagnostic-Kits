"""Dashboard asset and Persian live-monitoring UI tests."""

from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"


def test_dashboard_html_is_resolved_from_application_working_directory():
  assert STATIC_DIR.name == "static"
  assert (STATIC_DIR / "dashboard.html").is_file()


def test_dashboard_includes_live_telemetry_and_five_second_refresh():
  html = (STATIC_DIR / "dashboard.html").read_text(encoding="utf-8")
  assert 'id="liveMonitor"' in html
  assert 'api("/dashboard/live")' in html
  assert "window.setTimeout(pollDashboard, 5000)" in html


def test_dashboard_is_persian_rtl_and_includes_ruo_notice():
  html = (STATIC_DIR / "dashboard.html").read_text(encoding="utf-8")
  assert '<html lang="fa" dir="rtl">' in html
  assert "پایش زنده سامانه" in html
  assert "محیط پژوهشی (RUO)" in html
  assert "ورود خروجی دستگاه" in html


def test_dashboard_exposes_short_term_trends_and_operational_alerts():
  html = (STATIC_DIR / "dashboard.html").read_text(encoding="utf-8")
  assert 'id="trendGrid"' in html
  assert 'id="alertsPanel"' in html
  assert "telemetryHistory.length > 30" in html
  assert "r.cpu_percent >= 85" in html
