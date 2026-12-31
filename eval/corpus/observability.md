# Kestrel Cloud: Logs, Metrics and Scaling

## Logs
Runtime logs are kept for 1 day on Hobby, 7 days on Studio and 30 days on Scale. A single line can be 16 KB, and anything longer is cut. Follow logs live with `kes logs --follow`, or filter them with `--level error`. For longer storage, set up a log drain to Datadog, Grafana Loki or any HTTPS address. Log drains need Studio or Scale.

## Metrics
CPU, memory, request count and latency are collected every 15 seconds. Detailed data is kept for 14 days, then reduced to hourly averages that are kept for 13 months. Services can publish their own metrics in Prometheus format on `/metrics`, up to 200 series per service on Studio and 5,000 on Scale.

## Alerts
Alerts can be sent to email, Slack, PagerDuty or a webhook. An alert fires when its condition has been true for 5 minutes in a row, and the time can be set anywhere from 1 to 60 minutes. A new workspace has two alerts already set up: error rate above 5 percent and memory above 90 percent.

## Tracing
Kestrel accepts OpenTelemetry traces on port 4318. By default 10 percent of requests are sampled, and requests that end in an error are always kept. Traces are kept for 3 days on Studio and 15 days on Scale. Hobby has no tracing.

## Autoscaling
Studio services scale between 1 and 10 instances and Scale services between 1 and 100. A new instance is added when average CPU use stays above 70 percent for 60 seconds. An instance is removed after CPU use has been below 30 percent for 10 minutes. Hobby services always run a single instance and stop after 15 minutes without traffic.

## Instance sizes
Small instances have 0.5 CPU and 512 MB of memory. Medium has 1 CPU and 2 GB, large has 2 CPU and 8 GB, and extra large has 8 CPU and 32 GB. Changing the size starts a new deployment, with no downtime.

## Shutdown
When an instance is stopped, it gets a SIGTERM signal and then has 30 seconds to finish open requests before it is killed. The grace period can be raised to 300 seconds with `shutdown.grace` in `kestrel.toml`.
