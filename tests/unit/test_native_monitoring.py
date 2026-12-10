import json
from datetime import UTC, datetime
from pathlib import Path

from tools.native_monitoring import dashboard_link, write_monitoring_configs


def test_native_monitoring_uses_the_selected_ports_and_shared_dashboard(tmp_path):
    prometheus_config, provisioning = write_monitoring_configs(tmp_path, 18001, 19093)

    scrape = json.loads(prometheus_config.read_text())
    assert scrape["scrape_configs"][0]["static_configs"] == [{"targets": ["127.0.0.1:18001"]}]
    datasource = json.loads((provisioning / "datasources" / "prometheus.yaml").read_text())
    assert datasource["datasources"][0]["uid"] == "usage-prometheus"
    assert datasource["datasources"][0]["url"] == "http://127.0.0.1:19093"
    provider = json.loads((provisioning / "dashboards" / "usage-metering.yaml").read_text())
    dashboard_path = Path(provider["providers"][0]["options"]["path"])
    assert (dashboard_path / "usage-metering.json").is_file()


def test_dashboard_link_pins_the_completed_run_window():
    start = datetime(2026, 12, 10, 10, 30, tzinfo=UTC)
    end = datetime(2026, 12, 10, 10, 30, 30, tzinfo=UTC)

    link = dashboard_link(3003, start, end)

    assert link.startswith("http://127.0.0.1:3003/d/python-usage-metering?")
    assert f"from={int(start.timestamp() * 1000)}" in link
    assert f"to={int(end.timestamp() * 1000)}" in link
