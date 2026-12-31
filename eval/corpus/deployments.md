# Kestrel Cloud: Deployments

## Creating a deployment
Every push to the production branch creates a production deployment. Pushes to any other branch create a preview environment with its own URL. You can also deploy from a terminal with `kes deploy`, or `kes deploy --prod` for production. A build may run for at most 20 minutes on Hobby, 45 minutes on Studio and 90 minutes on Scale.

## Health checks
Before traffic moves to a new version, Kestrel calls the path set in `health.path`, which defaults to `/healthz`. The service must return a 200 status three times in a row, five seconds apart, within a 120 second window. If it does not, the deployment is marked failed with KES-3107 and the previous version keeps receiving traffic.

## Rollbacks
Run `kes rollback` to return to the previous production version, or `kes rollback <deployment-id>` for a specific one. A rollback reuses the stored image, so it does not run a build and usually finishes in under 15 seconds. Images are kept for 10 deployments on Studio and 50 on Scale. Hobby keeps only the previous image. Rolling back code does not undo database migrations.

## Traffic splitting
Scale workspaces can send a share of traffic to a new version with `kes deploy --prod --canary 10`, where the number is a percentage. The canary is promoted automatically after 30 minutes if its error rate stays below 1 percent. Otherwise it is withdrawn and the owner is notified.

## Preview environments
Preview environments go to sleep after 30 minutes without a request and wake on the next one, which adds a delay of about 4 seconds. They are deleted 7 days after their branch is merged or closed. Previews never receive production secrets. They use the values stored under the preview scope.

## Regions
Services run in Frankfurt (fra1), Virginia (iad1), Mumbai (bom1) or Sydney (syd1). The region is chosen when a service is created and cannot be changed afterwards. To move, create a new service in the target region, copy the data and switch the domain. Scale workspaces can run one service in up to three regions at once.

## Scheduled jobs
Cron jobs are defined in `kestrel.toml` under `[[jobs]]`. Schedules are always read as UTC. A job that is still running when its next start comes due is not started twice. The later run is skipped and logged as KES-3300. Jobs can run for up to 60 minutes.
