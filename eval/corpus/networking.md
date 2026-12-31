# Kestrel Cloud: Domains and Networking

## Custom domains
Add a domain under Project, Domains, then create a CNAME record pointing to `edge.kestrel.example`. For a root domain, use an ALIAS record, or an A record to 203.0.113.10 if your DNS provider has no ALIAS support. Most changes are visible within an hour, though some resolvers take up to 48 hours. Hobby projects can have 1 custom domain, Studio 20 and Scale has no limit.

## Certificates
TLS certificates are issued free of charge once DNS is correct, normally within 5 minutes. They last 90 days and are renewed 30 days before they run out. If a CAA record exists for the domain, it must allow `letsencrypt.org`. Scale customers can upload their own certificate, but then renewing it is up to them.

## Private network
Services in the same project and region reach each other at `<service>.internal` without leaving the private network. That traffic is free and does not count as outbound. Services in different regions must use public addresses unless the Scale mesh option is turned on.

## Fixed outbound addresses
By default outbound requests come from a changing pool of addresses. A fixed pair of addresses costs 25 USD per month per project. You need it when a partner only accepts connections from known addresses.

## Firewall
Rules can allow or block by address range, country or request path. They are checked from top to bottom and the first match wins. Studio allows 10 rules per project and Scale 200. Attack protection against traffic floods is always on for every plan and cannot be turned off.

## Request limits
Request bodies can be up to 100 MB. Larger files should go straight to object storage with a signed upload link. WebSocket connections are supported and are closed after 60 minutes, so clients should reconnect. HTTP/3 is on by default.

## Edge cache
Static files are cached at the edge for one year when their name contains a content hash, and for 5 minutes otherwise. API replies are not cached unless they send `Cache-Control: s-maxage`. Clear the cache with `kes cache purge`, which reaches every location within 10 seconds.
