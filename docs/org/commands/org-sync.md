# `pandoscope org sync ORG`

```text
pandoscope org sync ORG --meta META [--plan FILE] [--secrets DIR]
    [--release-bot-app SLUG --release-bot-client-id ID]
    [--board-url URL] [--template-ref REF] [--workdir DIR] [--dry-run]
```

Brings an [org](../../glossary/org.md) that `org init` set up to its org file,
for example after a new entry landed in it.

```sh
pandoscope org sync my-org --meta ~/src/meta \
  --release-bot-app my-release-bot --release-bot-client-id Iv23... \
  --dry-run
```

The org file is `--plan`, by default `org.yml` in the meta checkout.
The other flags mean what they mean for [`org init`](org-init.md).

## What `org sync` does

It runs, in order:

1. every entry's per-repo steps, without their reconcile step;
2. each reconciler once, for the whole **org**, as `org init` does;
3. the check, for every repo.

It is `org init` without what only a first setup does.
It keeps the **org**'s board but creates none.

A repo whose steps fail ends the run, before the next repo and before the reconcile.
The reconcile would otherwise protect a `main` that the repo's **stamp** has yet to reach.

A dry run reports a planned repo that does not exist yet as
`reconcile would reconcile (the repo does not exist yet)`.
A reconciler's `converged` then covers only the repos that exist, and says so.

## What `org sync` refuses

- an org file that does not name the agent login, under `agent`;
- an org file that does not list every repository of the **org**'s live listing;
- a `--secrets` directory that does not exist, since only `org init` seeds a missing one.

## Exit

It exits 1 while any reconciler reports `DRIFT` or `MANUAL` lines,
a check reports `MISSING`, or a step fails.
