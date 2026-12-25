# Pandoscope

Agentic engineering instrument: high-level commands that let any AI agent
run a Pandoscope-powered project as a self-improving software factory. It
stamps templates, installs skills, orchestrates build, review, and memory,
and hardens itself by turning every failure into a regression test.

## Install

Every surface delivers the same Python implementation at the same
version (see [docs/releasing.md](docs/releasing.md)):

```sh
uvx pandoscope --help   # Python (uv)
npx pandoscope --help   # Node — a launcher shim that bootstraps uv
```

Agent-native: install the repository as a Claude Code plugin to get the
`pandoscope-stamp` skill:

```text
/plugin marketplace add pandoscope/pandoscope
/plugin install pandoscope@pandoscope
```

## Quick start

Render the scaffold of the
[agentic-engineering-template](https://github.com/pandoscope/agentic-engineering-template)
into a new project directory:

```sh
pandoscope stamp my-app \
  -d agentic_project_name="My App" \
  -d agentic_repo_owner=my-org \
  --defaults
```

## Commands

- [`pandoscope stamp [DIRECTORY]`](https://github.com/pandoscope/agentic-engineering-template) renders the template's scaffold into a project directory (it wraps `copier copy`).
- [`pandoscope compose`](docs/compose.md) gives an agent session its role when the session starts.
- [`pandoscope order check FILE...`](docs/orders.md#pandoscope-order-check-file) validates waybill order files.
- [`pandoscope order place`](docs/orders.md#pandoscope-order-place) places a waybill order.
- [`pandoscope result check FILE...`](docs/orders.md#pandoscope-result-check-file) validates the result files of waybill orders
  against the result schema, `src/pandoscope/reinset/schemas/result.json`, one schema for every role an order names.
- [`pandoscope result end`](docs/orders.md#pandoscope-result-end) ends the result of the implementer order that fired the session,
  and pushes it on the order's branch.
- [`pandoscope shortcodes check FILE`](docs/orders.md#pandoscope-shortcodes-check-file) checks a shortcode map alone, without an order.

## Managing an org on GitHub

Pandoscope sets up an [org](docs/glossary/org.md) on GitHub
and keeps each of its repositories as the **org**'s config declares it.
[The command pages](docs/org/commands/README.md) document every command for it,
and [the guide](docs/org/README.md) explains the model and walks the flow end to end.

## Glossary

Ubiquitous language lives in `docs/glossary/`, one file per term. Resolve a
term and its transitive dependencies with `uvx disambiguate <term>`.

- The instrument: [Pandoscope](docs/glossary/pandoscope.md)
- The actors: [Principal](docs/glossary/principal.md),
  [Pando](docs/glossary/pando.md),
  [Pando cell](docs/glossary/pando-cell.md), [Org](docs/glossary/org.md),
  [Reinset](docs/glossary/reinset.md)
- Building blocks: [Pandoscope template](docs/glossary/pandoscope-template.md),
  [Org genome](docs/glossary/org-genome.md),
  [Template stamp](docs/glossary/template-stamp.md),
  [Agent session](docs/glossary/agent-session.md)
- Memory: [Memory repo](docs/glossary/memory-repo.md),
  [Decision-memory](docs/glossary/decision-memory.md),
  [Session-memory](docs/glossary/session-memory.md),
  [Evidence-memory](docs/glossary/evidence-memory.md),
  [Decision record](docs/glossary/decision-record.md),
  [Preference set](docs/glossary/preference-set.md),
  [Record contract](docs/glossary/record-contract.md)
- Decisions: [Grilling](docs/glossary/grilling.md)
