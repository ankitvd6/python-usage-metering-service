# Live metrics

Start the service, PostgreSQL, Prometheus, and Grafana with the monitoring overlay.

```sh
docker compose -f compose.yaml -f compose.observability.yaml up --build --wait
```

Open the [Python Usage Metering dashboard](http://127.0.0.1:3002/d/python-usage-metering)
and the [Prometheus targets page](http://127.0.0.1:9092/targets).
The monitoring ports bind to localhost. Set `GRAFANA_PORT` and
`PROMETHEUS_PORT` before starting Compose if those ports are in use.

Follow the [local load test guide](load-testing.md) to seed the database
and send traffic while the dashboard is open.

## Native demo

Use the [native demo command](advanced-run-guide.md#run-the-demo-without-docker) to
start Prometheus and Grafana without Docker. Open the
[native dashboard](http://127.0.0.1:3003/d/python-usage-metering).
The run prints a link to its exact time window and keeps the dashboard
open after FastAPI and PostgreSQL stop. The next invocation can display
Prometheus samples retained in `.native-demo/monitoring/`.

## Read the results

- **API requests per second** shows the rate for the write, tenant report,
  and member report endpoints.
- **API p95 response time** estimates the time within which 95% of
  measured requests complete at the server. Prometheus calculates the
  estimate from latency buckets over the latest 15 seconds.
- **Event outcomes** shows accepted events and identical retries counted
  after a successful commit.
- **HTTP errors** shows 4xx and 5xx responses. The JSON report also tracks
  client-side timeouts and requests dropped by the load driver before send.
  Use the JSON report for those drops because the API never received them.

The dashboard refreshes every five seconds. The JSON report measures p95
from each scheduled send time to the validated response. This includes
load-driver queue time and the round trip. Use that report to compare
runs. The dashboard shows all current traffic to the API, including
requests from other clients. Metrics use route templates and omit tenant
and event identifiers. The default Compose service starts without metrics.
