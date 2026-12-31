# Kestrel Cloud: Security and Access

## Roles
There are four roles. Owners can do everything, including billing and deleting the workspace. Admins manage members, projects and secrets but cannot see billing. Developers deploy and read logs, and can write secrets but not read them back. Viewers can only look at dashboards and logs. A workspace must always have at least one owner.

## Signing in
Two-factor authentication is optional on Hobby and Studio and required on Scale. SMS codes are not supported. Use an authenticator app or a hardware key. Someone who loses their second factor can use one of ten recovery codes. If those are gone too, an owner must remove and invite them again.

## Single sign-on
SAML and OpenID Connect are available on Scale only. Once single sign-on is enforced, password sign-in stops working for everyone except owners, who keep it as an emergency route. People removed from the identity provider lose access within 15 minutes.

## Secrets
Secrets are encrypted with AES-256 and are only decrypted when a service starts. Changing a secret does not affect services that are already running. Redeploy or restart them to pick up the new value. A secret can be up to 32 KB. Values that match a stored secret are replaced with asterisks in build and runtime logs.

## API tokens
Personal tokens start with `kes_pat_` and expire after 90 days at most. Deploy tokens start with `kes_dep_`, belong to a single project and can be made without an expiry date. If a token is found in a public GitHub repository, Kestrel revokes it automatically and emails its creator.

## Audit log
The audit log records sign-ins, role changes, secret changes and deployments. It is kept for 30 days on Studio and 400 days on Scale. Scale workspaces can stream it to an S3 bucket or a webhook. Entries cannot be edited or deleted, even by owners.

## Compliance
Kestrel holds SOC 2 Type II and ISO 27001 certificates. The reports are available to Scale customers after signing a confidentiality agreement. Kestrel is not certified for payment card data, so card numbers must not be stored on the platform.

## Reporting a vulnerability
Send reports to security@kestrel.example. The team replies within 24 hours. Rewards range from 100 to 10,000 USD depending on severity. Testing that slows the service for others is not allowed.
