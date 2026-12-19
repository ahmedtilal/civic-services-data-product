# 0004. Name the schemas after the ports

Status: accepted (part 5)

## Context

The product has an input port, an intermediate layer, and an output port. Part 4 named the intermediate schema `staging` while the command, the docs, and `product.yaml` already called the layer intermediate. The consumer schema was `products`. Layer names such as bronze, silver, and gold describe quality tiers, not what each layer is for.

## Decision

- **Intermediate** is the DuckDB schema `intermediate` (was `staging`). It holds `intermediate.service_requests` and `intermediate.rejects`.
- **ODP** (output data product port) is the DuckDB schema `odp` (was `products`). It holds the snapshot table `odp.service_requests_published` and the consumer view `odp.civic_service_requests`.
- **IDP** (input data product port) is the raw layer: unchanged CSV pages and a manifest under `data/raw/<run-id>/`, and a bucket in part 6. It is files, not a DuckDB schema, so there is no `idp` schema. The code keeps the names `raw`, `land-raw`, and `RawStore`, which say what the bytes are.
- Part 6 follows the same names for its datasets, such as `civic_services_intermediate` and `civic_services_odp`.
- Anything that is not a layer, such as an audit record of publishes, gets its own schema and stays out of `odp`, which is the consumer contract.

## Consequences

- Code, commands, docs, and schema names use the same word for each layer.
- A consumer queries `odp.civic_service_requests`. The name is project vocabulary, so the data product contract states it.
- A local `data/civic.duckdb` built before this change still has the old schemas. It is gitignored and rebuilt from raw: run `build-intermediate` and `publish-product` again.
- [ADR 0002](0002-intermediate-overwrites-the-interval.md) and [ADR 0003](0003-publish-a-gated-snapshot.md) use the new names.
