"""Run the usage metering demo with native PostgreSQL and optional monitoring."""

import argparse
import os
import re
import signal
import socket
import subprocess
import sys
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg

from tools.demo_seed import prepare_demo_seed
from tools.native_monitoring import (
    LOCAL_HOST,
    dashboard_link,
    running_http_service,
    running_monitoring,
    wait_for_api_scrape,
)

ADMIN_PASSWORD = "usage-admin-local"
DEMO_REPORT_TOKENS = (
    '{"demo-personal-token":{"tenant_id":1,"role":"personal_owner"},'
    '"demo-org-token":{"tenant_id":10001,"role":"organization_admin"},'
    '"demo-org-member-token":{"tenant_id":10001,"role":"organization_member"}}'
)


def require_postgres_tools() -> None:
    version_output = subprocess.check_output(["pg_ctl", "--version"], text=True)
    version_match = re.search(r"PostgreSQL\) (\d+)", version_output)
    if version_match is None or int(version_match[1]) < 15:
        raise RuntimeError("The native demo requires PostgreSQL 15 or later.")


def require_free_port(port: int, service_name: str) -> None:
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((LOCAL_HOST, port))
        except OSError as error:
            raise RuntimeError(f"{service_name} port {port} is unavailable.") from error


@contextmanager
def running_postgres(demo_directory: Path, database_port: int):
    data_directory = demo_directory / "postgres"
    postgres_log = demo_directory / "postgres.log"
    if not (data_directory / "PG_VERSION").exists():
        with TemporaryDirectory(dir=demo_directory) as private_directory:
            password_file = Path(private_directory) / "password"
            password_file.write_text(ADMIN_PASSWORD + "\n", encoding="utf-8")
            subprocess.run(
                [
                    "initdb",
                    "-D",
                    str(data_directory),
                    "--username=usage_admin",
                    "--auth=scram-sha-256",
                    f"--pwfile={password_file}",
                    "--encoding=UTF8",
                    "--locale=C",
                    "--no-instructions",
                ],
                check=True,
            )

    postgres_control = ["pg_ctl", "-D", str(data_directory)]
    status = subprocess.run([*postgres_control, "status"], capture_output=True, check=False)
    if status.returncode == 0:
        raise RuntimeError(f"PostgreSQL is already running for {demo_directory}.")

    print(f"Starting native PostgreSQL on port {database_port}.", flush=True)
    subprocess.run(
        [
            *postgres_control,
            "-l",
            str(postgres_log),
            "-w",
            "start",
            "-o",
            f"-h {LOCAL_HOST} -p {database_port} -c unix_socket_directories=",
        ],
        check=True,
    )
    try:
        yield
    finally:
        subprocess.run([*postgres_control, "-m", "fast", "-w", "stop"], check=True)


def prepare_database(admin_database_url: str) -> None:
    admin_server_url = admin_database_url.rsplit("/", 1)[0]
    with psycopg.connect(f"{admin_server_url}/postgres", autocommit=True) as connection:
        database_exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = 'usage_metering'"
        ).fetchone()
        if database_exists is None:
            connection.execute("CREATE DATABASE usage_metering")

    with psycopg.connect(admin_database_url) as connection:
        schema_exists = connection.execute("SELECT to_regclass('public.tenants')").fetchone()[0]
    if schema_exists is None:
        subprocess.run(
            ["psql", "-X", "-v", "ON_ERROR_STOP=1", admin_database_url, "-f", "db/001-schema.sql"],
            check=True,
        )

    with psycopg.connect(admin_database_url) as connection:
        fixtures_exist = connection.execute(
            "SELECT 1 FROM public.tenants WHERE tenant_id = 1"
        ).fetchone()
    if fixtures_exist is None:
        subprocess.run(
            ["psql", "-X", "-v", "ON_ERROR_STOP=1", admin_database_url, "-f", "db/002-demo.sql"],
            check=True,
        )


@contextmanager
def running_api(demo_directory: Path, database_port: int, api_port: int):
    base_url = f"http://{LOCAL_HOST}:{api_port}"
    log_path = demo_directory / "api.log"
    api_environment = {
        **os.environ,
        "USAGE_DATABASE_URL": (
            f"postgresql://usage_demo_app:usage-app-local@{LOCAL_HOST}:{database_port}/usage_metering"
        ),
        "USAGE_INGEST_TOKEN": "demo-ingest-token",
        "USAGE_REPORT_TOKENS": DEMO_REPORT_TOKENS,
        "USAGE_METRICS_ENABLED": "true",
    }
    api_command = [
        sys.executable,
        "-m",
        "uvicorn",
        "usage_metering.api:create_app",
        "--factory",
        "--host",
        LOCAL_HOST,
        "--port",
        str(api_port),
        "--no-access-log",
    ]
    with running_http_service(api_command, log_path, f"{base_url}/health/ready", api_environment):
        yield base_url


def run_demo(
    demo_directory: Path,
    database_port: int,
    api_port: int,
    *,
    monitoring_ports: tuple[int, int] | None = None,
    load_arguments: list[str] | None = None,
) -> int:
    if os.name != "posix":
        raise RuntimeError("The native demo runs on macOS and Linux.")
    import fcntl

    admin_database_url = (
        f"postgresql://usage_admin:{ADMIN_PASSWORD}@{LOCAL_HOST}:{database_port}/usage_metering"
    )
    demo_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (demo_directory / "demo.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(f"A native demo is already using {demo_directory}.") from error

        require_free_port(database_port, "PostgreSQL")
        require_free_port(api_port, "FastAPI")
        monitoring = nullcontext()
        if monitoring_ports is not None:
            prometheus_port, grafana_port = monitoring_ports
            require_free_port(prometheus_port, "Prometheus")
            require_free_port(grafana_port, "Grafana")
            monitoring = running_monitoring(demo_directory, api_port, prometheus_port, grafana_port)

        with monitoring as grafana_process:
            if monitoring_ports is not None:
                print(f"Live Grafana dashboard: {dashboard_link(grafana_port)}", flush=True)
            with running_postgres(demo_directory, database_port):
                prepare_database(admin_database_url)
                report_end_date = prepare_demo_seed(admin_database_url, datetime.now(UTC).date())
                with running_api(demo_directory, database_port, api_port) as base_url:
                    print(f"API docs: {base_url}/docs. Metrics: {base_url}/metrics.", flush=True)
                    if monitoring_ports is not None:
                        wait_for_api_scrape(prometheus_port, datetime.now(UTC))
                    started_at = datetime.now(UTC)
                    load_result = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "tools.load_test",
                            "--base-url",
                            base_url,
                            "--profile",
                            "burst",
                            "--report-end-date",
                            report_end_date.isoformat(),
                            *(load_arguments or ["--duration", "60"]),
                        ],
                        check=False,
                    )
                    if monitoring_ports is not None:
                        wait_for_api_scrape(prometheus_port, datetime.now(UTC))
                    finished_at = datetime.now(UTC)

            if grafana_process is not None:
                print(
                    f"Completed run dashboard: {dashboard_link(grafana_port, started_at, finished_at)}",
                    flush=True,
                )
                print("Press Ctrl+C to stop Grafana and Prometheus.", flush=True)
                try:
                    grafana_process.wait()
                except KeyboardInterrupt:
                    return load_result.returncode
                raise RuntimeError("Grafana stopped. See monitoring/grafana.log.")
            return load_result.returncode


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-monitoring", action="store_true", help="Save JSON and exit after the run."
    )
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--events-per-second", type=int, default=500)
    parser.add_argument("--reads-per-second", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=10)
    arguments = parser.parse_args()
    if min(arguments.duration, arguments.events_per_second, arguments.reads_per_second) < 1:
        parser.error("Duration and traffic rates must be positive.")
    if not 1 <= arguments.batch_size <= 500:
        parser.error("--batch-size must be between 1 and 500.")
    return arguments


def main() -> None:
    arguments = parse_arguments()
    try:
        database_port = int(os.environ.get("DATABASE_PORT", "55433"))
        api_port = int(os.environ.get("API_PORT", "8000"))
        monitoring_ports = None
        ports = [database_port, api_port]
        if not arguments.no_monitoring:
            monitoring_ports = (
                int(os.environ.get("PROMETHEUS_PORT", "9093")),
                int(os.environ.get("GRAFANA_PORT", "3003")),
            )
            ports.extend(monitoring_ports)
        if any(not 1024 <= port <= 65535 for port in ports):
            raise ValueError("Set the native demo ports between 1024 and 65535.")
        if len(set(ports)) != len(ports):
            raise ValueError("Set different ports for each native demo service.")
        require_postgres_tools()
        demo_directory = Path(os.environ.get("NATIVE_DEMO_DIR", ".native-demo")).resolve()
        load_arguments = [
            "--duration",
            str(arguments.duration),
            "--events-per-second",
            str(arguments.events_per_second),
            "--reads-per-second",
            str(arguments.reads_per_second),
            "--batch-size",
            str(arguments.batch_size),
        ]
        exit_status = run_demo(
            demo_directory,
            database_port,
            api_port,
            monitoring_ports=monitoring_ports,
            load_arguments=load_arguments,
        )
        raise SystemExit(exit_status)
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except FileNotFoundError as error:
        raise SystemExit(
            "Install PostgreSQL 15+ server and client tools and add them to PATH."
        ) from error
    except subprocess.CalledProcessError as error:
        raise SystemExit(
            f"A native demo command failed with exit status {error.returncode}."
        ) from error
    except (OSError, ValueError, RuntimeError, psycopg.Error) as error:
        raise SystemExit(str(error)) from error


def interrupt_demo(*_) -> None:
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt_demo)
    main()
