# Troubleshooting syncs

## Sync fails with 401 Unauthorized

A 401 error means the source rejected Fluxgate's credentials. The most common causes are a rotated API key, an expired OAuth token or a removed user. Reconnect the source from Connections, then re-run the sync. If OAuth tokens keep expiring, check the source's session policy.

## Sync is slow

Large first syncs can take several hours. Later syncs are incremental. If incremental syncs slow down, check whether the source table lost the cursor column (usually updated_at).

## Schema change warnings

When a source column is removed, Fluxgate keeps the column in the warehouse and marks it as deprecated rather than deleting data.
