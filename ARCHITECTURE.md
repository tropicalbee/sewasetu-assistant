# Architecture

The maintained architecture, module contracts, authentication sequence and data
flows are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Runtime source is the installable `src/sevasetu` package. Browser and MCP adapters
share pension policy and transactional persistence; database assets, infrastructure,
development services and evaluations have separate directories.
