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

## Commands

### `pandoscope stamp [DIRECTORY]`

Render the
[agentic-engineering-template](https://github.com/pandoscope/agentic-engineering-template)
scaffold into a project directory (wraps `copier copy`).

```sh
pandoscope stamp my-project \
  -d agentic_project_name="My Project" \
  -d agentic_repo_owner=me \
  --defaults
```

### `pandoscope compose`

Compose the session-time reinset from a SessionStart hook: see [docs/compose.md](docs/compose.md).

### `pandoscope order check FILE...`

Validate waybill order files: see [docs/orders.md](docs/orders.md#pandoscope-order-check-file).

### `pandoscope shortcodes check FILE`

Check a shortcode map alone, without an order: see [docs/orders.md](docs/orders.md#pandoscope-shortcodes-check-file).

More commands land as the tool grows.

## Managing an org on GitHub

These commands set up an [org](docs/glossary/org.md) on GitHub
and keep each of its repositories as the **org**'s config declares it.

- `pandoscope org init ORG` creates the **org**'s repositories, [stamps](docs/glossary/template-stamp.md) them and reconciles their settings.
- `pandoscope org sync ORG` brings an **org** that `org init` set up back to its `org.yml`.
- `pandoscope init repo --meta META` writes the entry of a new member repository into the config.
- `pandoscope status repo NAME --meta META` shows how a member repository stands against the config, and changes nothing.
- `pandoscope apply repo NAME --meta META` writes a member repository's config to the forge.

[The guide](docs/org/README.md) explains the model and walks the flow end to end.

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
