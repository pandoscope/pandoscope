# `pandoscope status org --meta DIR`

```text
pandoscope status org --meta DIR [--json] [--workdir DIR] [--as LOGIN]
```

How a whole [org](../../glossary/org.md) stands against its `org.yml`.
It never changes anything, neither on the forge nor in local files.
`DIR` is a checkout of the **org**'s config repository,
or the directory that [`init org`](init-org.md) wrote before the config is committed.

## What `status org` prints

Its first line names the account it acts as and the account its commits carry,
as [`init org`](init-org.md#the-account-it-acts-as) chooses and checks it.
The token must hold the `repo` and `admin:org` scopes:
the forge shows an org's Actions variables and secrets only with the latter.

Its second line names the **org**, the forge plan the **org** is on,
the recorded protection of `main` with the plan it was chosen for, the config, and the grade.
[output.md](../output.md#grades) defines the grades.

Then it prints one line per record, the **org** first:

- the plan: a plan other than the one recorded is `MANUAL`, to check the protection chosen;
- the protection, measured against the plan:
  it is `MANUAL` and unsupported only where the recorded protection needs what the plan cannot hold,
  such as `rulesets` on private repositories under the free plan;
  `none` is a `NOTE`;
- the board, the release bot and the **org**'s variables, each with what `apply` would do;
  a release-bot app that is installed on the **org** but not recorded in `org.yml` is `MANUAL`:
  record it, or delete the app so that `apply` creates it;
  its key on the forge is the release bot's, never an undeclared secret;
  a variable on the forge that `org.yml` does not declare is `MANUAL`;
- each secret once: a file that is empty or missing is `MISSING`,
  naming the file, its purpose and the secrets directory, and nothing else is said of that secret;
  a secret the **org** holds is a `NOTE` with its update time,
  and a `CHANGE` where its file is newer than the forge's secret:
  `apply` would replace it from that file;
- the agent's membership of the **org** ([The agent's access](../README.md#the-agents-access));
- from a checkout, whether `meta` runs the snapshot check, the job `pandoscope snapshot` of `.github/workflows/snapshot.yml` that runs `pandoscope status snapshot` on every pull request:
  without it nothing holds a config pull request until `apply` has run, which is `MANUAL`, with the job to add;
- the [drift](../README.md#drift) of the **org** from `snapshot/org.yml`;
  before the first one is committed, one line says that `apply` writes the first.
- the forge plan's limits, once for the **org**, with the repositories they hold for:
  rulesets and settings that the plan does not hold on a private repository.

Then each repository of `org.yml`, in its order, as [`status repo`](status-repo.md) reports it,
reconciled dry by `pandoscope`'s own reconcilers on what `org.yml` declares
([The reconcilers](../README.md#the-reconcilers)).
Before the **org**'s first snapshot, a repository on the forge says once that it has no snapshot yet,
instead of drift.
A repository whose `main` has commits is not **stamped** again;
where its first commit is not the agent's, verified by the forge, a `NOTE` says who made it.
A repository's copy of a secret whose file is newer than the copy is a `CHANGE` the same way.
A reconciler's line about a secret whose file is empty is left out:
the secret's own record says it once, and the reconcile's count leaves it out too.
A check's count of its points is left out where the one line below it says the same.

## What `status org` refuses

- a `DIR` without `org.yml`, or an `org.yml` without the org section or the agent;
  where `DIR` is no git checkout but the clone that the bootstrap's last line names (`<init dir>-clone`),
  and the **org**'s `meta` holds `org.yml`, the refusal gives the command that clones it, not `init org`;
- an `org.yml` that leaves out a repository of the **org**'s live listing;
- an account that is not an owner of the **org**, or a token that lacks a scope it needs.

A call to the forge that fails is one `error:` line with the remedy.
