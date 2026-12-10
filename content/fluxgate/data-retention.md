# Data retention

## Pipeline data

Fluxgate does not keep a copy of the rows it moves. Data passes through memory and short-lived encrypted buffers and is deleted as soon as it has been loaded into the customer's warehouse, at most 24 hours later if a load is retried.

## Logs and metadata

Sync logs and run history are kept for 30 days on Growth and 90 days on Enterprise. Starter keeps 7 days of logs.

## After cancellation

When a customer cancels, their workspace, configuration and logs are deleted within 30 days. Customers can ask for earlier deletion by contacting support.
