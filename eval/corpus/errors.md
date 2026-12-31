# Kestrel Cloud: Error Reference

## Build errors
**KES-2001: Build command failed.** The build command returned a non-zero exit code. Read the last lines of the build log for the cause.
**KES-2004: Out of memory during build.** The build used more than its 4 GB of memory. Turn on large builds in the project settings to get 16 GB. Large builds use minutes at twice the normal rate.
**KES-2010: Lockfile out of date.** The dependency file and the lockfile do not match. Run your package manager's install command locally and commit the updated lockfile.
**KES-2015: Build timed out.** The build ran past the limit for your plan. Enable the dependency cache, which usually cuts build time by half.

## Deployment errors
**KES-3102: Port not detected.** The service did not listen on the port given in the `PORT` variable within 60 seconds. Bind to 0.0.0.0 rather than localhost.
**KES-3107: Health check failed.** The health path did not return enough successful responses in time. Check that the path is right and does not require sign-in.
**KES-3110: Image too large.** The built image is larger than 8 GB. Use a smaller base image and exclude test data.
**KES-3300: Job skipped.** The previous run of the scheduled job had not finished. Make the job shorter or run it less often.

## Runtime errors
**KES-5002: Bad gateway.** The service closed the connection before replying. This is most often caused by a crash or by a keep-alive timeout shorter than the router's 75 seconds.
**KES-5004: Gateway timeout.** The service did not reply within 100 seconds. Move long work to a background job.
**KES-5008: Memory limit reached.** The instance used more memory than its size allows and was restarted. Look for leaks or choose a larger instance.
**KES-5029: Too many requests.** The client went over the rate limit configured for the service. Wait for the number of seconds given in the `Retry-After` header.

## Database errors
**KES-7001: Too many connections.** All direct connections are in use. Switch to the pooled address.
**KES-7005: Storage limit reached.** The database has reached 2 TB and has become read-only. Delete data or move large tables to object storage.
**KES-7012: Database paused.** A Hobby database went 7 days without a connection. Open it in the dashboard to resume it, which takes about a minute.

## Account errors
**KES-9001: Workspace is read-only.** Payment has failed repeatedly. Update the card to restore access straight away.
**KES-9003: Spending limit reached.** New builds are blocked until the limit is raised or the month ends.
