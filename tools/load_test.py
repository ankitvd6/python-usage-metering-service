"""Measure concurrent writes and tenant reports through the HTTP API."""

import argparse
import asyncio
import json
import math
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx


@dataclass(frozen=True)
class LoadProfile:
    duration: int
    events_per_second: int
    reads_per_second: int
    arrival_wave_size: int
    write_profile: str = "spread"


LOAD_PROFILES = {
    "sustained": LoadProfile(
        duration=60, events_per_second=120, reads_per_second=10, arrival_wave_size=4
    ),
    "burst": LoadProfile(
        duration=30, events_per_second=500, reads_per_second=10, arrival_wave_size=4
    ),
    "hot-member": LoadProfile(
        duration=30,
        events_per_second=1200,
        reads_per_second=100,
        arrival_wave_size=8,
        write_profile="hot-member",
    ),
}
DEFAULT_LOAD = LoadProfile(
    duration=60, events_per_second=120, reads_per_second=10, arrival_wave_size=1
)


@dataclass
class TrafficResults:
    offered_requests: int = 0
    dropped_requests: int = 0
    accepted_events: int = 0
    peak_in_flight_requests: int = 0
    errors: Counter = field(default_factory=Counter)
    successful_latencies_ms: list[float] = field(default_factory=list)
    route_latencies_ms: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))


@dataclass
class MixedTrafficOverlap:
    requests_in_flight: Counter = field(default_factory=Counter)
    peak_in_flight_when_mixed: int = 0

    def request_started(self, traffic_group):
        self.requests_in_flight[traffic_group] += 1
        concurrent_writes = self.requests_in_flight["writes"]
        concurrent_reads = self.requests_in_flight["reads"]
        if concurrent_writes and concurrent_reads:
            self.peak_in_flight_when_mixed = max(
                self.peak_in_flight_when_mixed, concurrent_writes + concurrent_reads
            )
        return self.requests_in_flight[traffic_group]

    def request_finished(self, traffic_group):
        self.requests_in_flight[traffic_group] -= 1


def percentile(sorted_latencies, percentile_fraction):
    if not sorted_latencies:
        return None
    position = math.ceil(len(sorted_latencies) * percentile_fraction) - 1
    return round(sorted_latencies[position], 2)


def summarize_latencies(latencies_ms):
    sorted_latencies = sorted(latencies_ms)
    return {
        "p50_ms": percentile(sorted_latencies, 0.50),
        "p95_ms": percentile(sorted_latencies, 0.95),
        "p99_ms": percentile(sorted_latencies, 0.99),
    }


def summarize_traffic(results, elapsed_seconds):
    successful_requests = len(results.successful_latencies_ms)
    return {
        "offered_requests": results.offered_requests,
        "finished_requests": successful_requests + sum(results.errors.values()),
        "successful_requests": successful_requests,
        "errors": dict(results.errors),
        "dropped_requests": results.dropped_requests,
        "peak_in_flight_requests": results.peak_in_flight_requests,
        "achieved_requests_per_second": round(successful_requests / elapsed_seconds, 2),
        **summarize_latencies(results.successful_latencies_ms),
        "by_route": {
            route: {"successful_requests": len(latencies), **summarize_latencies(latencies)}
            for route, latencies in sorted(results.route_latencies_ms.items())
        },
    }


def authorization_header(token):
    return {"Authorization": f"Bearer {token}"}


def choose_write_target(request_number, write_profile):
    if write_profile == "hot-member":
        return 10001, 1
    group_number, slot = divmod(request_number, 5)
    if slot < 2:
        # Forty percent of writes share an organization but use different members.
        return 10001, 1 + (slot + group_number * 2) % 50
    if slot == 2:
        return 1 + (group_number * 37) % 10_000, 1
    return 10001 + (group_number * 73 + slot) % 1_000, 1 + (group_number // 1_000) % 10


def make_event(member_id, occurred_at, event_number):
    if event_number % 10 < 7:
        metric, quantity = "api_requests", 1
    elif event_number % 10 < 9:
        metric, quantity = "compute_time", 5 + event_number % 100_000
    else:
        metric, quantity = "storage_written", 1024 + event_number % 20_971_520
    return {
        "event_id": str(uuid4()),
        "member_id": member_id,
        "occurred_at": occurred_at,
        "metric": metric,
        "quantity": quantity,
    }


async def send_event_batch(client, arguments, request_number, batch_size):
    tenant_id, member_id = choose_write_target(request_number, arguments.write_profile)
    occurred_at = datetime.now(UTC).isoformat()
    first_event_number = request_number * arguments.batch_size
    events = [
        make_event(member_id, occurred_at, first_event_number + event_offset)
        for event_offset in range(batch_size)
    ]
    response = await client.post(
        f"/v1/tenants/{tenant_id}/events",
        headers=authorization_header(arguments.ingest_token),
        json={"events": events},
    )
    response.raise_for_status()
    result = response.json()
    if result != {"accepted": batch_size, "duplicates": 0}:
        raise ValueError("Write acknowledgment does not match the submitted batch")
    return "record_events", result["accepted"]


async def read_usage_report(client, arguments, request_number, report_end_date):
    report_slot = request_number % 5
    if report_slot < 2:
        route = "personal_week"
        tenant_id, token, days = 1, arguments.personal_token, 7
        report_path, result_field = "usage", "totals"
    elif report_slot < 4:
        route = "organization_week"
        tenant_id, token, days = 10001, arguments.organization_token, 7
        report_path, result_field = "usage", "totals"
    else:
        route = "organization_members_month"
        tenant_id, token, days = 10001, arguments.organization_token, 30
        report_path, result_field = "usage/members", "members"
    report_start_date = report_end_date - timedelta(days=days)
    response = await client.get(
        f"/v1/tenants/{tenant_id}/{report_path}",
        headers=authorization_header(token),
        params={
            "start_date": report_start_date.isoformat(),
            "end_date": report_end_date.isoformat(),
        },
    )
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict) or result.get("tenant_id") != tenant_id:
        raise ValueError("Report did not identify the requested tenant")
    if (
        result.get("start_date") != report_start_date.isoformat()
        or result.get("end_date") != report_end_date.isoformat()
    ):
        raise ValueError("Report did not use the requested date range")
    if not isinstance(result.get(result_field), list):
        raise TypeError(f"Report did not include a {result_field} list")
    if not result[result_field]:
        raise ValueError("Report is empty. Check the seed and the report date range.")
    return route, 0


async def run_traffic(
    *,
    start_time,
    request_count,
    requests_per_second,
    worker_count,
    queue_capacity,
    send_request,
    arrival_wave_size,
    traffic_group,
    overlap,
):
    pending_requests = asyncio.Queue(maxsize=queue_capacity)
    results = TrafficResults()

    async def send_scheduled_requests():
        while True:
            scheduled_request = await pending_requests.get()
            try:
                if scheduled_request is None:
                    return
                request_number, planned_arrival = scheduled_request
                requests_in_flight = overlap.request_started(traffic_group)
                results.peak_in_flight_requests = max(
                    results.peak_in_flight_requests, requests_in_flight
                )
                try:
                    route, accepted_events = await send_request(request_number)
                except httpx.HTTPStatusError as error:
                    results.errors[f"HTTP {error.response.status_code}"] += 1
                except (httpx.RequestError, TypeError, ValueError) as error:
                    results.errors[type(error).__name__] += 1
                else:
                    latency_ms = (perf_counter() - planned_arrival) * 1000
                    results.successful_latencies_ms.append(latency_ms)
                    results.route_latencies_ms[route].append(latency_ms)
                    results.accepted_events += accepted_events
                finally:
                    overlap.request_finished(traffic_group)
            finally:
                pending_requests.task_done()

    async with asyncio.TaskGroup() as task_group:
        for worker_number in range(worker_count):
            task_group.create_task(send_scheduled_requests(), name=f"worker-{worker_number + 1}")

        for request_number in range(request_count):
            position_in_wave = request_number % arrival_wave_size
            first_request_in_wave = request_number - position_in_wave
            planned_arrival = start_time + first_request_in_wave / requests_per_second
            if position_in_wave == 0:
                await asyncio.sleep(max(0, planned_arrival - perf_counter()))
            results.offered_requests += 1
            try:
                pending_requests.put_nowait((request_number, planned_arrival))
            except asyncio.QueueFull:
                results.dropped_requests += 1

        await pending_requests.join()
        for _ in range(worker_count):
            await pending_requests.put(None)

    return results


async def run_benchmark(arguments):
    planned_events = arguments.duration * arguments.events_per_second
    planned_write_requests = math.ceil(planned_events / arguments.batch_size)
    planned_read_requests = arguments.duration * arguments.reads_per_second
    report_end_date = arguments.report_end_date or (datetime.now(UTC).date() + timedelta(days=1))

    async with httpx.AsyncClient(
        base_url=arguments.base_url,
        timeout=arguments.timeout_seconds,
        limits=httpx.Limits(
            max_connections=arguments.write_workers + arguments.read_workers,
            max_keepalive_connections=arguments.write_workers + arguments.read_workers,
        ),
    ) as client:

        async def write_request(request_number):
            remaining_events = planned_events - request_number * arguments.batch_size
            return await send_event_batch(
                client, arguments, request_number, min(remaining_events, arguments.batch_size)
            )

        async def read_request(request_number):
            return await read_usage_report(client, arguments, request_number, report_end_date)

        if arguments.profile is not None:
            try:
                readiness = await client.get("/health/ready")
                readiness.raise_for_status()
                for report_slot in (0, 2, 4):
                    await read_request(report_slot)
            except (httpx.HTTPError, TypeError, ValueError) as error:
                raise SystemExit(
                    f"Load test preflight failed: {error}\n"
                    "Start the service and seed historical data. "
                    "For an older seed, set --report-end-date to the day after its last UTC day."
                ) from error

        started_at = datetime.now(UTC).isoformat()
        start_time = perf_counter() + 0.1
        overlap = MixedTrafficOverlap()
        write_results, read_results = await asyncio.gather(
            run_traffic(
                start_time=start_time,
                request_count=planned_write_requests,
                requests_per_second=arguments.events_per_second / arguments.batch_size,
                worker_count=arguments.write_workers,
                queue_capacity=arguments.queue_capacity,
                send_request=write_request,
                arrival_wave_size=arguments.arrival_wave_size,
                traffic_group="writes",
                overlap=overlap,
            ),
            run_traffic(
                start_time=start_time,
                request_count=planned_read_requests,
                requests_per_second=arguments.reads_per_second,
                worker_count=arguments.read_workers,
                queue_capacity=arguments.queue_capacity,
                send_request=read_request,
                arrival_wave_size=arguments.arrival_wave_size,
                traffic_group="reads",
                overlap=overlap,
            ),
        )

    elapsed_seconds = max(arguments.duration, perf_counter() - start_time)
    write_measurement = summarize_traffic(write_results, elapsed_seconds)
    read_measurement = summarize_traffic(read_results, elapsed_seconds)
    passed = (
        write_results.accepted_events == planned_events
        and overlap.peak_in_flight_when_mixed >= 2
        and not read_results.errors
        and not write_results.errors
        and not read_results.dropped_requests
        and not write_results.dropped_requests
        and len(read_results.successful_latencies_ms) == planned_read_requests
        and write_measurement["p95_ms"] <= arguments.write_p95_limit_ms
        and read_measurement["p95_ms"] <= arguments.read_p95_limit_ms
    )
    return {
        "started_at_utc": started_at,
        "load_profile": arguments.profile,
        "offered_duration_seconds": arguments.duration,
        "elapsed_seconds_including_drain": round(elapsed_seconds, 3),
        "offered_events_per_second": arguments.events_per_second,
        "offered_reads_per_second": arguments.reads_per_second,
        "planned_events": planned_events,
        "accepted_events": write_results.accepted_events,
        "achieved_events_per_second": round(write_results.accepted_events / elapsed_seconds, 2),
        "write_profile": arguments.write_profile,
        "batch_size": arguments.batch_size,
        "arrival_wave_size": arguments.arrival_wave_size,
        "write_workers": arguments.write_workers,
        "read_workers": arguments.read_workers,
        "queue_capacity_per_group": arguments.queue_capacity,
        "peak_in_flight_when_mixed": overlap.peak_in_flight_when_mixed,
        "report_end_date_utc_exclusive": report_end_date.isoformat(),
        "write_p95_limit_ms": arguments.write_p95_limit_ms,
        "read_p95_limit_ms": arguments.read_p95_limit_ms,
        "writes": write_measurement,
        "reads": read_measurement,
        "passed": passed,
    }


def parse_arguments(command_line=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--profile", choices=LOAD_PROFILES, help="Local workload preset.")
    parser.add_argument("--duration", type=int, help="Seconds of scheduled traffic.")
    parser.add_argument("--events-per-second", type=int)
    parser.add_argument("--reads-per-second", type=int)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument(
        "--arrival-wave-size",
        type=int,
        help="Schedule this many requests together per traffic group at the same average rate.",
    )
    parser.add_argument("--write-workers", type=int, default=8)
    parser.add_argument("--read-workers", type=int, default=8)
    parser.add_argument(
        "--queue-capacity",
        type=int,
        default=200,
        help="Pending requests allowed per traffic group.",
    )
    parser.add_argument("--timeout-seconds", type=float, default=5)
    parser.add_argument("--write-p95-limit-ms", type=float, default=500)
    parser.add_argument("--read-p95-limit-ms", type=float, default=250)
    parser.add_argument("--write-profile", choices=["spread", "hot-member"])
    parser.add_argument("--report-end-date", type=date.fromisoformat)
    parser.add_argument("--output", type=Path, help="Also save the JSON result to this file.")
    parser.add_argument(
        "--ingest-token",
        default=os.environ.get("USAGE_BENCHMARK_INGEST_TOKEN", "demo-ingest-token"),
    )
    parser.add_argument(
        "--personal-token",
        default=os.environ.get("USAGE_BENCHMARK_PERSONAL_TOKEN", "demo-personal-token"),
    )
    parser.add_argument(
        "--organization-token",
        default=os.environ.get("USAGE_BENCHMARK_ORG_TOKEN", "demo-org-token"),
    )
    arguments = parser.parse_args(command_line)
    profile = LOAD_PROFILES.get(arguments.profile, DEFAULT_LOAD)
    for setting, profile_value in vars(profile).items():
        if getattr(arguments, setting) is None:
            setattr(arguments, setting, profile_value)
    positive_settings = (
        arguments.duration,
        arguments.events_per_second,
        arguments.reads_per_second,
        arguments.write_workers,
        arguments.read_workers,
        arguments.queue_capacity,
        arguments.arrival_wave_size,
        arguments.timeout_seconds,
        arguments.write_p95_limit_ms,
        arguments.read_p95_limit_ms,
    )
    if any(not math.isfinite(setting) or setting <= 0 for setting in positive_settings):
        parser.error(
            "Durations, rates, worker counts, queue capacity, timeouts, and limits must be positive."
        )
    if not 1 <= arguments.batch_size <= 500:
        parser.error("--batch-size must be between 1 and 500.")

    return arguments


def main():
    arguments = parse_arguments()
    if arguments.profile is not None and arguments.output is None:
        results_directory = Path("benchmark-results")
        results_directory.mkdir(exist_ok=True)
        run_time = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        arguments.output = results_directory / f"{run_time}-{arguments.profile}-{uuid4()}.json"

    if arguments.profile is not None:
        print(
            f"Running {arguments.profile} for {arguments.duration}s at "
            f"{arguments.events_per_second} events/s and {arguments.reads_per_second} reports/s.",
            file=sys.stderr,
            flush=True,
        )
    measurement = asyncio.run(run_benchmark(arguments))
    formatted_measurement = json.dumps(measurement, indent=2)
    print(formatted_measurement)
    if arguments.output is not None:
        arguments.output.write_text(formatted_measurement + "\n", encoding="utf-8")
        print(f"Results saved to {arguments.output}", file=sys.stderr)
    if not measurement["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
