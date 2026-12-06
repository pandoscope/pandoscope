# Org commands

This page describes each command that manages an [org](../glossary/org.md).
[The guide](README.md) explains the model that the terms here come from,
and [output.md](output.md) describes what `status` and `apply` print and how they exit.
`pandoscope <command> --help` prints each command's flags.

## `pandoscope org init ORG`

```text
pandoscope org init ORG --meta META
    [--project PROJECT --description DESCRIPTION --approver APPROVER... | --plan FILE]
    [--secrets DIR] [--release-bot-app SLUG --release-bot-client-id ID]
    [--board-url URL] [--template-ref REF] [--workdir DIR] [--dry-run]
```

Creates an **org**'s repos,
[stamps](../glossary/template-stamp.md) them,
and seeds them with the reconcilers of a meta checkout.

```sh
pandoscope org init my-org \
  --project my-app --description "My app." \
  --approver pando-genet \
  --meta ~/src/meta \
  --release-bot-app my-release-bot --release-bot-client-id Iv23... \
  --dry-run
```

### The repo plan

Without `--plan`, the repo plan is the default one:
`meta`, the project's code repo, the [memory repos](../glossary/memory-repo.md)
and `waybill`, all private.
`--project` names the code repo, `--description` gives its purpose,
and each `--approver` names a human login whose Approve satisfies the merge gate.
`session-memory` and `waybill` take direct pushes,
so branch protection and the merge bot leave them out.
`waybill` is created with a README and is not **stamped**.

`--plan FILE` reads the plan from an org file instead,
which replaces `--project`, `--description` and `--approver`.
[The guide](README.md#the-org-file) describes the file.
`pandoscope org plan ORG --project … --description … --approver …` prints the default plan as such a file,
to edit and commit.

### What `org init` does

It runs these phases in order:

1. **Create** every planned repo that the **org** does not hold yet (`gh repo create`).
2. **Stamp** every planned repo that carries no **stamp** yet,
   at the ref that `--template-ref` names,
   and push the **stamp** as the first commit on `main`.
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
The credentials step sets `SESSION_MEMORY_REPO` to the name of the [session-memory](../glossary/session-memory.md) repo,
and leaves it out when the plan has none.

### The board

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

### Secrets

Generated confs, reconciler state and the secret material live in `--secrets`,
by default `<meta>/.secrets/orgs/<org>`, which meta gitignores.
The first run lays out an empty placeholder file per secret there.
Fill them, then run the command again.

### Dry run and exit

`--dry-run` creates and **stamps** nothing, and passes `--dry-run` to every reconciler.
The command exits 1 while any reconciler reports `DRIFT` or `MANUAL` lines.
It is safe to re-run: it leaves existing repos and **stamps** alone.

### What the host needs

- `jq`, bash 4.4 or newer, and `prek`;
- `gh`, authenticated as an **org** owner with the `repo`, `admin:org` and `project` scopes.

Installing the release-bot app on the **org** is a manual step that the run reports.

## `pandoscope org sync ORG`

```text
pandoscope org sync ORG --meta META [--plan FILE] [--secrets DIR]
    [--release-bot-app SLUG --release-bot-client-id ID]
    [--board-url URL] [--template-ref REF] [--workdir DIR] [--dry-run]
```

Brings an **org** that `org init` set up to its org file,
for example after a new entry landed in it.

```sh
pandoscope org sync my-org --meta ~/src/meta \
  --release-bot-app my-release-bot --release-bot-client-id Iv23... \
  --dry-run
```

The org file is `--plan`, by default `org.yml` in the meta checkout.
The other flags mean what they mean for [`org init`](#pandoscope-org-init-org).

### What `org sync` does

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

### What `org sync` refuses

- an org file that does not name the agent login, under `agent`;
- an org file that does not list every repository of the **org**'s live listing;
- a `--secrets` directory that does not exist, since only `org init` seeds a missing one.

### Exit

It exits 1 while any reconciler reports `DRIFT` or `MANUAL` lines,
a check reports `MISSING`, or a step fails.

## `pandoscope org release-bot ORG`

```text
pandoscope org release-bot ORG --meta META [--name NAME] [--secrets DIR] [--drag]
```

Creates the **org**'s release-bot GitHub App through GitHub's app-manifest flow,
and keeps its private key.
Every **stamped** workflow mints its token from this app.

```sh
pandoscope org release-bot my-org --meta ~/src/meta --name my-app-release-bot
```

### What `org release-bot` does, in order

1. It opens the secrets directory and locks it until the key is kept.
   The directory is `--secrets`, by default `<meta>/.secrets/orgs/<org>`.
   Missing directories are created with mode 0700,
   and the secrets directory ends up with mode 0700.
2. It makes sure that GitHub's API answers over verified TLS.
3. It makes sure that no public GitHub App has the name.
4. It prints what to check on GitHub.
   It then opens a page in the browser, from a file only you can read,
   that sends the app's manifest to GitHub:
   owned by the **org** and installable only there,
   no webhook, no events,
   and the permissions that the **stamped** workflows need:
   merges, releases, template updates and the **org**'s project board.
5. GitHub's page must create the app it names for the **org**.
   After "Create GitHub App" the browser lands on `https://github.com/organizations/<org>/settings/apps`,
   with a one-time code and the flow's random `state` in the address.
   Paste that address into the terminal; it is not shown.
   The command takes the code only from that page,
   with this flow's state and one plain code,
   and asks again, up to three times, for anything else.
6. It exchanges the code for the app's credentials at once,
   in one HTTPS request of its own to api.github.com.
   It keeps them only if the app belongs to the **org**,
   carries the requested name and the slug that name gives,
   holds exactly the release bot's permissions,
   and subscribes to no events.
7. It first writes the **org**, slug, app id and client ID to `release-bot.json` in the secrets directory.
   It then writes the private key to `RELEASE_BOT_PRIVATE_KEY.pem` next to it.
   Both go through temp files with mode 0600, in the directory as it was opened and checked.
   It flushes the key to the drive before it links the key into place.
   On a filesystem without hard links the key is created in place, never over an existing file.
   Temp files that an interrupted run left behind are removed.
8. It prints the slug, the app id, the client ID and the key's path,
   and opens the app's install page last: choose all repositories there.

The client secret is not kept, nothing secret is printed,
and a failed exchange never shows the code.

The credentials step of [`org init`](#pandoscope-org-init-org) reads the key from the secrets directory.
`org init` takes the app's slug from `--release-bot-app` and its client ID from `--release-bot-client-id`.
The command prints both.

### The name

The name defaults to `<org>-release-bot`, shortened to fit.
It takes up to 34 letters, digits and single inner hyphens,
so its lowercase is the slug that GitHub gives it.
App names are unique across GitHub.
A public app of that name stops the command before the browser opens.
A private one only shows on GitHub's form:
stop there and run again with another `--name`,
because an app renamed on that form is refused.

### `--drag`

A browser with several profiles opens links in the profile used last,
which may not be the one logged in as an **org** owner.
With `--drag` the command opens no browser.
It shows the manifest page in Finder, to drag into the right window,
and prints the install link to copy into the same window.

### What `org release-bot` refuses

Before GitHub creates anything, it refuses:

- an **org** that is not a GitHub org name;
- a name of another shape;
- a secrets directory that is not yours, not a real directory, or writable by anybody else;
- a path to it with a directory above that is neither yours nor root's,
  or that others can write and is not sticky;
- a path through a symlink that is not root's in a directory only root can change;
- a path with `..`;
- a secrets directory that already holds a key: move the key away to replace the app;
- a secrets directory that another run holds, after waiting a few seconds for its lock;
- a GitHub API that does not answer over verified TLS;
- a name that a public app has.

The empty placeholder that the credentials seed lays out is not a key, and gets filled.

After GitHub created the app, it refuses an app that is not the one asked for,
and a slug or client ID without GitHub's shapes, before anything is written.
An app it refuses is to be deleted, never kept.

### When a run stops

If the browser lands anywhere other than the **org**'s apps page, do not paste:
delete the new app on the **org**'s apps page.
If the flow stops before the key is kept, the command names the **org**'s apps page.
Delete the app there before running again,
because a key fetched with its code stays valid until the app is gone.

### How `org release-bot` exits

It exits 0 once the key is kept and the install page is opened.
Most refusals print `error:` and exit 2:
those of the **org**, the name, the secrets directory's checks and lock, the pasted address and the app.
A key already in the secrets directory, an unreachable API or a failed exchange stops the command with exit 1.

### What `org release-bot` needs on the host

The command needs no `gh`:
the exchange takes no token,
and the browser is where you are logged in as an **org** owner.
`--drag` shows the page in Finder on macOS;
elsewhere it prints the page's path to drag.

## `pandoscope init repo --meta META`

```text
pandoscope init repo --meta META [--name NAME] [--kind KIND] [--store STORE]
    [--purpose PURPOSE] [--private | --public] [--agent LOGIN]
    [--approver LOGIN...] [--template-ref REF]
```

A wizard for a new member repository of an **org** whose config runs.
It writes the repository's entry into `org.yml` at the root of the config checkout, `--meta`.
It uses the reconcilers' confs under `scripts/` there unchanged.
It changes nothing on the forge.

```sh
pandoscope init repo --meta ~/src/meta --name my-repo --kind code \
  --purpose "My repo." --private
```

### What `init repo` does

It asks only what the flags and the org file leave open:
the name, kind, purpose and visibility,
and the agent login when the org file names none.
It refuses `--agent` and `--approver` when the org file names another agent or other approvers.
The file's value stands.
Change it in the file itself, in a config pull request.

A **stamped** entry names the template ref that `apply` **stamps** at:
the ref that `--template-ref` gives, or the default.
A plain entry takes no `--template-ref`.

An **org** without an `org.yml` gets a first one,
which lists every repository of its live listing.
One screen lists each field that the first file lacks:
each field of those repositories that the forge does not hold,
and the agent and the approvers when no flag gives them.
The questions then follow in that order.
The purposes asked there go into `org.yml` only;
setting the repositories' descriptions on the forge is a separate step.

Its last screen shows the entry itself first,
each field with where it came from: a flag, or asked.
It then shows what the repository would get from the config as it stands:

- each setting, variable, secret file, protection rule, collaborator rule and app,
  with the conf entry it comes from;
  a secret file shows as present or missing, and is never read;
- what siblings of the same kind get that it does not;
- the template ref, the commit it resolves to, and every **stamp** answer, defaults included;
  a default that only the **stamp** can compute is said to be computed then,
  and is never shown as its template source;
- the agent's access, and what grants it;
- the person's steps, and the notes.

It asks for one confirmation of that screen.
Only then does it write the entry into `org.yml`,
keeping the file's comments and order.
Without a terminal it asks nothing.
A run that lacks a flag for a question then ends with a `not written` line that names each such flag,
and exits 2, as for refused input.
A run with every flag shows the screen and writes nothing.

Once it has written the entry, it prints the command that commits `org.yml`.
The commit is the agent's, signed, as `apply`'s snapshot commit is.
Where the agent's signing setup is missing, that line is `MANUAL` and names the setup first.

Its last line is the `apply` command to run
from the branch of the entry's config pull request,
once an approver has approved it.

## `pandoscope status repo NAME --meta META`

```text
pandoscope status repo NAME --meta META [--json] [--workdir DIR]
```

How a member repository stands against its config.
It never changes anything, neither on the forge nor in local files.

### What `status` prints

Its first line names the **org**, the config commit and the grade.
The first line also says when the entry is not committed yet.
[output.md](output.md#grades) defines the grades.

Then it prints one line per record:

- what `apply` would do, step by step;
- the [drift](README.md#drift) of the forge from the committed snapshot;
- a `NOTE` per secret, with its update time.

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

### What `status` and `apply` refuse

`status` and `apply` refuse the same input:

- a config checkout without `org.yml`,
  as on the default branch before the first config pull request merges;
  the refusal names the branch of each open pull request that adds it;
- a config whose `scripts/lib/scope.sh` does not declare `SYNC_REPOS_CONTRACT=2`;
- the flags `--secrets`, `--release-bot-app`, `--release-bot-client-id` and `--board-url`,
  because the **org**'s own settings files name all of that;
- a standalone repository, one with a config file of its own (`pandoscope.yml`);
  these commands manage only the member repositories of an **org**.

## `pandoscope apply repo NAME --meta META`

```text
pandoscope apply repo NAME --meta META [--json] [--force] [--workdir DIR]
```

The only command that writes to the forge.
The owner runs it at a terminal, from the branch of the config pull request, before the merge.

### What `apply` does, in order

1. It refuses a config checkout with uncommitted changes,
   and names the snapshot when that is the only one.
   It refuses a branch that lacks the newest commit of the default branch.
2. It prints the config commit that it applies, the branch and its pull request.
3. It compares the forge with the committed snapshot `snapshot/<name>.yml`.
   It refuses, before any write, when the two differ in what it would write.
   The refusal updates the snapshot and prints the drift, ready to review and commit.
4. A section of the forge that the caller may not read is an `UNREAD` line, as in `status`.
   It refuses, before any write and with exit 3, when that section is one it writes.
5. It shows the plan, one line per change, each deletion a `DELETE` line of its own.
6. It refuses, before any write, a plan with a **stamp**
   when the token that `gh` uses lacks the `workflow` scope that the push needs.
7. It refuses, before the approval, a plan with a **stamp** when [the agent's signing setup](README.md#the-agent-that-signs-the-stamp) fails:
   - `.secrets/agent.gitconfig` is missing;
   - the file signs with anything but SSH;
   - it names a key that is not one of the agent's signing keys on the forge;
   - it names a key that cannot make a trial signature, because its private key is not in ssh-agent;
   - `GIT_AUTHOR_*` or `GIT_COMMITTER_*` in the environment would name someone else.

   Each refusal names what to set up.
   The command shows the plan, then the refusal, and exits 1, with or without a terminal.
8. It writes nothing until the pull request's head is the config checked out
   and every check on that head is green, the merge-approval check among them.
   Each check run and each status counts, several of one name too.
   The snapshot gate turns green only after `apply`, so it is left out.
   The [principal](../glossary/principal.md) may override the checks with `--force`.
   `--force` names each check it overrode, and never reaches a reconciler.
9. It asks for approval at a terminal.
   Without one it stops after the plan, and says approval is needed.
10. It creates the repository.
11. It **stamps** `main`'s first commit at the full commit that the entry's template ref resolves to.
    The **stamp** passes its own hooks first.
    The commit is pushed only when it carries the agent's name and a signature.
12. It reconciles the repository with meta's own scripts, confs and secrets directory,
    narrowed with `SYNC_REPOS=only:<name>`.
    It sets a secret that is missing, and leaves one that exists alone.
13. After the reconcile, it compares the forge with every setting that a reconciler reported fixed.
    A setting that the forge did not take is `DRIFT`, not done.
14. It checks the repository.
15. It writes the snapshot of what it acted on, also when a step failed, with the steps that ran.
    It prints the commands that commit the snapshot onto the same branch, with a prepared message.
    The commit command makes the commit the agent's, signed, as the **stamp** is:
    it names the agent's git config file, its login and its noreply address.
    Where that file is not set up, the line is `MANUAL` and names the setup first.
    Its last line names the pull request to merge.
    When the read of the forge after the writes fails, the snapshot is a `FAILED` line instead,
    and the run exits 1.

A rerun from the same config pull request's branch resumes where the last run stopped.

### What `apply` refuses

It refuses what [`status` refuses](#what-status-and-apply-refuse),
and each refusal of the steps above.

## `pandoscope status snapshot --meta META`

```text
pandoscope status snapshot --meta META [--base REF]
```

A check that the config repository runs on each config pull request.
It holds the pull request until it carries the snapshot of each entry that it adds or changes.
It reads git only: it calls no forge and needs no credential.
`--meta` is a checkout of the pull request's head.

### What `status snapshot` checks

The pull request's changes run from the merge base of `--base` and the commit checked out to that commit.
`--base` is the branch that the pull request merges into.
By default it is `origin/$GITHUB_BASE_REF`, which GitHub Actions sets in a `pull_request` run,
and `origin/HEAD` elsewhere.

It reads `org.yml` at both ends, each entry as the plan reads it.
An `org.yml` written another way with the same entries changes no entry.
Where the base has no `org.yml`, as in the **org**'s first config pull request,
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

A pull request that changes only snapshots passes.

A change to a file under `scripts/`, or to the approvers or the agent in `org.yml`, is a `NOTE`.
Each applies to every repository it scopes over,
and the check requires no snapshot for it.
Run `apply repo` for each of those repositories.

### What `status snapshot` prints

Its first line names the pull request's commits, the base and the newest config commit.
Then it prints one line per entry that the pull request adds or changes,
in the form of [`status repo`'s records](output.md#records).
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

### In the config repository's workflow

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
