from time import perf_counter

from fastapi import FastAPI, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)

USAGE_ROUTES = {
    ("POST", "/v1/tenants/{tenant_id}/events"),
    ("GET", "/v1/tenants/{tenant_id}/usage"),
    ("GET", "/v1/tenants/{tenant_id}/usage/members"),
}


class UsageMetrics:
    def __init__(self, app: FastAPI):
        self.registry = CollectorRegistry()
        self.request_count = Counter(
            "usage_http_requests",
            "Usage API requests by method, route template, and status.",
            ("method", "route", "status"),
            registry=self.registry,
        )
        self.request_duration = Histogram(
            "usage_http_request_duration_seconds",
            "Time spent serving a usage API request in seconds.",
            ("method", "route"),
            buckets=(0.005, 0.010, 0.025, 0.050, 0.100, 0.250, 0.500, 1, 2, 5, 10),
            registry=self.registry,
        )
        event_count = Counter(
            "usage_events",
            "Events accepted or recognized as duplicates by a committed batch.",
            ("outcome",),
            registry=self.registry,
        )
        self.accepted_events = event_count.labels(outcome="accepted")
        self.duplicate_events = event_count.labels(outcome="duplicate")

        @app.get("/metrics", include_in_schema=False)
        def scrape_metrics() -> Response:
            return Response(
                content=generate_latest(self.registry),
                headers={"Content-Type": CONTENT_TYPE_LATEST},
            )

        @app.middleware("http")
        async def measure_usage_request(request: Request, call_next) -> Response:
            started_at = perf_counter()
            status_code = 500
            try:
                response = await call_next(request)
                status_code = response.status_code
                return response
            finally:
                matched_route = request.scope.get("route")
                route_template = getattr(matched_route, "path", None)
                if (request.method, route_template) in USAGE_ROUTES:
                    duration_seconds = perf_counter() - started_at
                    self.request_count.labels(request.method, route_template, status_code).inc()
                    self.request_duration.labels(request.method, route_template).observe(
                        duration_seconds
                    )
