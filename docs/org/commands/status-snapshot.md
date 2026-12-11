# `pandoscope status snapshot --meta META`

```text
pandoscope status snapshot --meta META [--base REF]
```

A check that the config repository runs on each config pull request.
It holds the pull request until it carries the snapshot of each entry that it adds or changes.
It reads git only: it calls no forge and needs no credential.
`--meta` is a checkout of the pull request's head.

## What `status snapshot` checks

The pull request's changes run from the merge base of `--base` and the commit checked out to that commit.
`--base` is the branch that the pull request merges into.
By default it is `origin/$GITHUB_BASE_REF`, which GitHub Actions sets in a `pull_request` run,
and `origin/HEAD` elsewhere.

It reads `org.yml` at both ends, each entry as the plan reads it.
An `org.yml` written another way with the same entries changes no entry.
Where the base has no `org.yml`, as in the [org](../../glossary/org.md)'s first config pull request,
every entry is added.

For each entry that the pull request adds or changes, it requires:

- `snapshot/<name>.yml` is part of the pull request;
- `apply` took the snapshot (`taken.by` is `apply`);
- none of the snapshot's steps failed;
- the commit that the snapshot records (`taken.config`) has the pull request's newest config commit as its config.

A config commit changes `org.yml` or a file under `scripts/`.
The config of a commit is its newest config commit,
the commit itself or the newest one before it.
`apply` records the commit it runs at.
After a refusal, the owner commits its snapshot and runs `apply` again.
That run's commit then changes no config,
so its snapshot counts for the config commit before it.
A commit that changes no config, such as the snapshot's own, keeps a snapshot current.

Where `org.yml` holds `org_settings`,
a pull request that changes `org.yml` at all, a comment included,
also requires `snapshot/org.yml` by the same four rules:
an [`apply org`](apply-org.md) of the pull request's newest config commit writes it.
So the org section, the approvers and the agent, which no entry holds,
cannot merge before `apply org` has written them.
An `org.yml` without `org_settings` is one `apply org` refuses,
so there the check requires no `snapshot/org.yml`.

A pull request that changes only snapshots passes.

A change to a file under `scripts/` is a `NOTE`,
and so is a change to the approvers or the agent in an `org.yml` without `org_settings`.
Each applies to every repository it scopes over,
and the check requires no snapshot for it.
Run `apply repo` for each of those repositories.

## What `status snapshot` prints

Its first line names the pull request's commits, the base and the newest config commit.
Then it prints one line per entry that the pull request adds or changes,
and one line for the org's own snapshot when an `org.yml` with `org_settings` changed,
in the form of [`status repo`'s records](../output.md#records).
The line is `OK` when the entry's snapshot is in.
Otherwise it is `MISSING`.
A `MISSING` line names the `apply` to run, and which of these holds:

- the snapshot is not part of the pull request;
- the snapshot is from a refusal, or from an `apply` whose step failed;
- the snapshot records another config commit, or a commit that the checkout lacks.

It exits 0 when every entry's snapshot is in, notes allowed, and 1 when one is `MISSING`.
It exits 2 for refused input:
a base that git does not know,
a base that shares no commit with the head,
a head without `org.yml`,
or an `org.yml` that the plan cannot read.

## In the config repository's workflow

The check is named `pandoscope snapshot`.
`apply` leaves a check of that name out of the checks it waits for,
because it can turn green only after `apply`.
The checkout needs the pull request's head, not the merge commit that a `pull_request` run checks out by default,
and the whole history, so that the base is there:

```yaml
jobs:
  snapshot:
    name: pandoscope snapshot
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
          fetch-depth: 0
      - uses: astral-sh/setup-uv@v6
      - run: uvx pandoscope status snapshot --meta .
```
