# Kestrel Cloud: Managed Databases

## Engines
Kestrel offers managed PostgreSQL 15 and 16, and a Redis-compatible cache. MySQL is not available. PostgreSQL storage starts at 1 GB and grows on its own in 5 GB steps up to 2 TB. Storage can grow but never shrink.

## Connections
A small PostgreSQL instance accepts 60 direct connections, a medium one 200 and a large one 500. Serverless functions should use the pooled address on port 6432, which accepts up to 5,000 clients. The pooler runs in transaction mode, so session features such as `LISTEN` and advisory locks need the direct address on port 5432.

## Backups
Full backups run every night at 02:00 in the database's region. They are kept for 7 days on Studio and 35 days on Scale. Hobby databases are not backed up. Backups are encrypted and stored in a second region.

## Point-in-time recovery
Scale databases can be restored to any second within the last 14 days. A restore always creates a new database next to the old one, so nothing is overwritten. Expect roughly 10 minutes per 100 GB. When it finishes, point your service at the new address and remove the old database.

## Failover
High availability adds a standby in another zone and doubles the price of the instance. If the primary stops answering for 30 seconds, the standby takes over. Applications see dropped connections for up to 60 seconds and must reconnect. Replication to the standby is synchronous, so committed transactions are not lost.

## Upgrades
Minor versions are applied during the weekly maintenance window, which defaults to Sunday 04:00 to 05:00 UTC. Major versions are never applied automatically. Start one with `kes db upgrade --to 16`, which needs between 2 and 10 minutes of downtime. Take a manual backup first, because a major upgrade cannot be reversed.

## Slow queries
Any statement that takes longer than 500 milliseconds is written to the slow query log. The log is kept for 3 days. The threshold can be changed with the `slow_query_ms` setting, but not below 50.

## Cache
The cache holds data in memory only and is emptied on restart. When it is full, the least recently used keys are removed first. Do not use it as the only copy of anything.
