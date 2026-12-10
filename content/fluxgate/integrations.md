# Integrations

## Warehouses (destinations)

Fluxgate loads data into Snowflake, Google BigQuery, Amazon Redshift, Databricks and PostgreSQL.

## Snowflake

The Snowflake destination uses key-pair authentication. Fluxgate creates its own schema per pipeline and needs a role with USAGE on the warehouse and CREATE SCHEMA on the database. Loads use Snowflake's COPY INTO through an internal stage, so no external bucket is required.

## Sources

Fluxgate reads from Salesforce, HubSpot, Stripe, Zendesk, Shopify, Google Ads, PostgreSQL, MySQL, MongoDB and Amazon S3, among more than 40 connectors.

## Custom sources

Customers on Growth and Enterprise can add a custom REST source by describing the endpoint, pagination and authentication in a YAML file. Fluxgate does not support custom SOAP or FTP sources.
