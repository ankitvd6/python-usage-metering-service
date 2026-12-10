"""Start the native Prometheus scraper and provision the shared Grafana dashboard."""

import json
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from shutil import which
from subprocess import STDOUT, Popen, TimeoutExpired
from time import monotonic, sleep
from urllib.request import urlopen

LOCAL_HOST = "127.0.0.1"
DASHBOARD_UID = "python-usage-metering"


def dashboard_link(
    grafana_port: int, start: datetime | None = None, end: datetime | None = None
) -> str:
    url = f"http://{LOCAL_HOST}:{grafana_port}/d/{DASHBOARD_UID}"
    if start is not None and end is not None:
        return f"{url}?from={int(start.timestamp() * 1000)}&to={int(end.timestamp() * 1000)}"
    return url


def write_config(path: Path, config: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # JSON is valid YAML and keeps file paths and URLs safely quoted.
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def write_monitoring_configs(
    monitoring_directory: Path, api_port: int, prometheus_port: int
) -> tuple[Path, Path]:
    prometheus_config = monitoring_directory / "prometheus.yaml"
    provisioning = monitoring_directory / "provisioning"
    dashboard_directory = Path(__file__).resolve().parents[1] / "monitoring/grafana/dashboards"
    write_config(
        prometheus_config,
        {
            "global": {"scrape_interval": "2s"},
            "scrape_configs": [
                {
                    "job_name": "usage-metering",
                    "static_configs": [{"targets": [f"{LOCAL_HOST}:{api_port}"]}],
                }
            ],
        },
    )
    write_config(
        provisioning / "datasources/prometheus.yaml",
        {
            "apiVersion": 1,
            "datasources": [
                {
                    "name": "Prometheus",
                    "uid": "usage-prometheus",
                    "type": "prometheus",
                    "access": "proxy",
                    "url": f"http://{LOCAL_HOST}:{prometheus_port}",
                    "isDefault": True,
                    "jsonData": {"timeInterval": "2s"},
                }
            ],
        },
    )
    write_config(
        provisioning / "dashboards/usage-metering.yaml",
        {
            "apiVersion": 1,
            "providers": [
                {
                    "name": "Usage Metering",
                    "type": "file",
                    "options": {"path": str(dashboard_directory)},
                }
            ],
        },
    )
    return prometheus_config, provisioning


def grafana_home(grafana_executable: str) -> Path:
    configured_home = os.environ.get("GRAFANA_HOME")
    binary_home = Path(grafana_executable).resolve().parent.parent
    candidates = (
        [Path(configured_home)] if configured_home else [binary_home, binary_home / "share/grafana"]
    )
    for candidate in candidates:
        if (candidate / "conf/defaults.ini").is_file():
            return candidate.resolve()
    raise RuntimeError("Set GRAFANA_HOME to the Grafana directory containing conf/defaults.ini.")


@contextmanager
def running_http_service(
    command: list[str],
    log_path: Path,
    readiness_url: str,
    environment: dict | None = None,
    *,
    timeout_seconds: int = 30,
):
    with (
        log_path.open("a", encoding="utf-8") as log_file,
        Popen(
            command, stdout=log_file, stderr=STDOUT, env=environment, start_new_session=True
        ) as process,
    ):
        try:
            deadline = monotonic() + timeout_seconds
            while process.poll() is None and monotonic() < deadline:
                try:
                    with urlopen(readiness_url, timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    pass
                sleep(0.2)
            else:
                raise RuntimeError(f"{command[0]} did not become ready. Read {log_path}.")
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except TimeoutExpired:
                    process.kill()


@contextmanager
def running_monitoring(
    demo_directory: Path, api_port: int, prometheus_port: int, grafana_port: int
):
    prometheus_executable = which("prometheus")
    grafana_executable = which("grafana")
    if not prometheus_executable or not grafana_executable:
        raise RuntimeError("Install prometheus and grafana on PATH, or use --no-monitoring.")

    monitoring_directory = demo_directory / "monitoring"
    prometheus_config, provisioning = write_monitoring_configs(
        monitoring_directory, api_port, prometheus_port
    )
    prometheus_url = f"http://{LOCAL_HOST}:{prometheus_port}"
    grafana_url = f"http://{LOCAL_HOST}:{grafana_port}"
    prometheus_command = [
        prometheus_executable,
        f"--config.file={prometheus_config}",
        f"--storage.tsdb.path={monitoring_directory / 'prometheus-data'}",
        "--storage.tsdb.retention.time=7d",
        f"--web.listen-address={LOCAL_HOST}:{prometheus_port}",
    ]
    grafana_command = [
        grafana_executable,
        "server",
        f"--homepath={grafana_home(grafana_executable)}",
    ]
    grafana_environment = {
        **os.environ,
        "GF_SERVER_HTTP_ADDR": LOCAL_HOST,
        "GF_SERVER_HTTP_PORT": str(grafana_port),
        "GF_PATHS_DATA": str(monitoring_directory / "grafana-data"),
        "GF_PATHS_LOGS": str(monitoring_directory / "grafana-logs"),
        "GF_PATHS_PLUGINS": str(monitoring_directory / "grafana-plugins"),
        "GF_PATHS_PROVISIONING": str(provisioning),
        "GF_AUTH_ANONYMOUS_ENABLED": "true",
        "GF_AUTH_ANONYMOUS_ORG_ROLE": "Viewer",
        "GF_AUTH_BASIC_ENABLED": "false",
        "GF_ANALYTICS_REPORTING_ENABLED": "false",
        "GF_ANALYTICS_CHECK_FOR_UPDATES": "false",
        "GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES": "false",
    }
    with (
        running_http_service(
            prometheus_command, monitoring_directory / "prometheus.log", f"{prometheus_url}/-/ready"
        ),
        running_http_service(
            grafana_command,
            monitoring_directory / "grafana.log",
            f"{grafana_url}/api/dashboards/uid/{DASHBOARD_UID}",
            grafana_environment,
            timeout_seconds=60,
        ) as grafana_process,
    ):
        yield grafana_process


def wait_for_api_scrape(prometheus_port: int, after: datetime) -> None:
    targets_url = f"http://{LOCAL_HOST}:{prometheus_port}/api/v1/targets"
    deadline = monotonic() + 12
    while monotonic() < deadline:
        try:
            with urlopen(targets_url, timeout=1) as response:
                targets = json.load(response)["data"]["activeTargets"]
        except OSError:
            targets = []
        for target in targets:
            if target["health"] == "up" and datetime.fromisoformat(target["lastScrape"]) >= after:
                return
        sleep(0.2)
    raise RuntimeError("Prometheus did not scrape the native API. See monitoring/prometheus.log.")
