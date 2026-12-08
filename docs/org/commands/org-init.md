# `pandoscope org init ORG`

```text
pandoscope org init ORG --meta META
    [--project PROJECT --description DESCRIPTION --approver APPROVER... | --plan FILE]
    [--secrets DIR] [--release-bot-app SLUG --release-bot-client-id ID]
    [--board-url URL] [--template-ref REF] [--workdir DIR] [--dry-run]
```

Creates an [org](../../glossary/org.md)'s repos,
[stamps](../../glossary/template-stamp.md) them,
and seeds them with the reconcilers of a meta checkout.

```sh
pandoscope org init my-org \
  --project my-app --description "My app." \
  --approver pando-genet \
  --meta ~/src/meta \
  --release-bot-app my-release-bot --release-bot-client-id Iv23... \
  --dry-run
```

## The repo plan

Without `--plan`, the repo plan is the default one:
`meta`, the project's code repo, the [memory repos](../../glossary/memory-repo.md)
and `waybill`, all private.
`--project` names the code repo, `--description` gives its purpose,
and each `--approver` names a human login whose Approve satisfies the merge gate.
`session-memory` and `waybill` take direct pushes,
so branch protection and the merge bot leave them out.
`waybill` is created with a README and is not **stamped**.

`--plan FILE` reads the plan from an org file instead,
which replaces `--project`, `--description` and `--approver`.
[The guide](../README.md#the-org-file) describes the file.
`pandoscope org plan ORG --project … --description … --approver …` prints the default plan as such a file,
to edit and commit.

## What `org init` does

It runs these phases in order:

1. **Create** every planned repo that the **org** does not hold yet (`gh repo create`).
2. **Stamp** every planned repo that carries no **stamp** yet,
   at the ref that `--template-ref` names,
   and push the **stamp** as the first commit on `main`.
   A **stamp** passes its own hooks first (`prek run --all-files`);
   one without a hook configuration has no hooks to pass.
   `--workdir` holds the clones; by default it is a temporary directory.
3. **Reconcile** by running meta's `scripts/sync-gh-*.sh` against the **org**:
   settings, rulesets, Actions credentials, then collaborators.

**Stamping** comes before reconciling:
the rulesets protect `main`, and the **stamp** is a direct push to it.

The reconcilers read confs written for the new **org**.
Settings, rulesets and collaborators reuse meta's own confs:

- their `ORG=` line names the new **org**;
- the rulesets' `except:` scopes name the plan's direct-push repos;
- the settings conf also makes `main` the default branch of every planned repo.

The credentials conf is generated from the flags,
because every value in meta's copy belongs to the `pandoscope` **org**.
`--release-bot-app` names the slug of the **org**'s release-bot app,
and `--release-bot-client-id` its client ID.
Without `--release-bot-app` the credentials step is skipped.
The credentials step sets `SESSION_MEMORY_REPO` to the name of the [session-memory](../../glossary/session-memory.md) repo,
and leaves it out when the plan has none.

## The board

The **org** variable `PROJECT_BOARD_URL` records the **org**'s project board,
the one that the add-to-project workflow files into.
`--board-url` sets it.
Without the flag, the command keeps a recorded board.
With none recorded, it adopts the **org**'s only open project,
or creates one titled after the **org** when there is none.
Several open projects and no record stop the run with a list to pass `--board-url` from.
The command then records the board in the variable, with or without a release bot,
and leaves a variable that already holds it alone.
A dry run says it would set it.
The `board:` line says whether the board was found, adopted, created or given.

## Secrets

Generated confs, reconciler state and the secret material live in `--secrets`,
by default `<meta>/.secrets/orgs/<org>`, which meta gitignores.
The first run lays out an empty placeholder file per secret there.
Fill them, then run the command again.

## Dry run and exit

`--dry-run` creates and **stamps** nothing, and passes `--dry-run` to every reconciler.
The command exits 1 while any reconciler reports `DRIFT` or `MANUAL` lines.
It is safe to re-run: it leaves existing repos and **stamps** alone.

## What the host needs

- `jq`, bash 4.4 or newer, and `prek`;
- `gh`, authenticated as an **org** owner with the `repo`, `admin:org` and `project` scopes.

Installing the release-bot app on the **org** is a manual step that the run reports.
