# `pandoscope status repo NAME --meta META`

```text
pandoscope status repo NAME --meta META [--json] [--workdir DIR]
```

How a member repository stands against its config.
It never changes anything, neither on the forge nor in local files.

## What `status` prints

Its first line names the [org](../../glossary/org.md), the config commit and the grade.
The first line also says when the entry is not committed yet.
[output.md](../output.md#grades) defines the grades.

Then it prints one line per record:

- what `apply` would do, step by step;
- the [drift](../README.md#drift) of the forge from the committed snapshot;
- a `NOTE` per secret, with its update time;
  with `pandoscope`'s own reconcilers, a secret whose file is newer than the forge's secret
  is also a `CHANGE`: `apply` would replace it from that file.

It compares the forge with the committed snapshot.
It says when the working tree holds a newer snapshot that waits to be committed.

A repository that the caller does not see is reported as
`absent in the snapshot; not visible to <caller> (absent, or private and unreadable); config declares it`,
followed by what `apply` would do.
An owner of the **org** sees every repository of it,
so for an owner such a repository is reported as absent.

Where a **stamp** is due and the token that `gh` uses lacks the `workflow` scope that its push needs,
the first commit step is a `MANUAL` line for the owner.
That line names `gh auth refresh -h github.com -s workflow`.

### The stamp of a `main` with commits

Neither command **stamps** a `main` that has commits.
Where the entry declares a **stamp**, as every kind but `plain` does,
both read `.copier-answers.agentic.yml`, the answers file that a **stamp** records, on the default branch.
The first commit step names the repository:

- without the file, it is a `MISSING` line that says the **stamp** is missing;
- for a store entry whose file names another subtemplate than the entry's `store`, or none,
  it is a `MANUAL` line that names both.

Neither command reconciles such a repository:
its reconcile step is a `SKIPPED` line, and `apply` writes nothing to the repository.
The check still reads it.

## What `status` and `apply` refuse

`status` and `apply` refuse the same input:

- a config checkout without `org.yml`,
  as on the default branch before the first config pull request merges;
  the refusal names the branch of each open pull request that adds it;
- a config that runs its own reconcilers ([The reconcilers](../README.md#the-reconcilers))
  and whose `scripts/lib/scope.sh` does not declare `SYNC_REPOS_CONTRACT=2`;
- the flags `--secrets`, `--release-bot-app`, `--release-bot-client-id` and `--board-url`,
  because the **org**'s own settings files name all of that;
- a standalone repository, one with a config file of its own (`pandoscope.yml`);
  these commands manage only the member repositories of an **org**.
