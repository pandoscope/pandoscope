# Managing an org on GitHub

[Pandoscope](../glossary/pandoscope.md) sets up an [org](../glossary/org.md) on GitHub.
It then keeps each repository of the **org** as the **org**'s config declares it.
A person changes the config in a pull request.
Once its checks are green, the owner applies the config, and only then does the forge change.
An approver then approves the pull request with the snapshot that `apply` took, and it merges.

This guide explains the model and walks the flow end to end.
[The command pages](commands/README.md) describe each command,
and [output.md](output.md) describes what `status` and `apply` print.

## The model

### The config repository

The **org**'s config lives in its meta repository.
Every command takes a checkout of it as `--meta`.
The checkout holds:

- `org.yml`, the org file, at its root;
- the snapshot of each member repository, as `snapshot/<name>.yml`;
- `.secrets/`, which git ignores there.

Under `.secrets/` lie the **org**'s secret material, one file per secret,
and the file that names the agent's signing key.
The checkout holds no scripts: `pandoscope` reconciles the **org** itself
([The reconcilers](#the-reconcilers)).

### The org file

`org.yml` lists one entry per repository,
so an **org** can hold several code repos,
only the [memory repos](../glossary/memory-repo.md) it uses,
and repo names of its own.
It lists every repository of the **org**'s live listing.
A command refuses a file that leaves one out,
so no command reads a partial file as the whole **org**.
The file also names the approvers,
and under `agent` the login that the **org**'s agent sessions act as.
For a new **org**, `pandoscope init org` writes the first file;
for an **org** with repositories, `pandoscope init repo` writes it from the live listing.
A file looks like this:

```yaml
org: example-org
approvers: [principal-login]
repos:
  - {name: meta, title: Meta, kind: docs, purpose: Org-level docs.}
  - {name: app, kind: code, purpose: The app.}
  - {name: helper, kind: code, purpose: The helper.}
  - name: pando-session-memory
    kind: store
    store: session-memory
    purpose: Session store.
    direct_pushes: true
```

Each entry's `kind` says how its repository is made:

- a `code` or `docs` repository is [stamped](../glossary/template-stamp.md) as a project;
- a `store` repository is **stamped** from the subtemplate that its `store` field names;
- a `plain` repository is created with a README and is not **stamped**.

A **stamped** entry can name its template ref as `template_ref`:
a tag, a branch or a commit of the template.
`apply` **stamps** the repository at the commit that this ref resolves to.
An entry without `template_ref` is **stamped** at the default ref of the installed `pandoscope`.
`init repo` writes the ref into each new **stamped** entry.

Above the repositories, the org section `org_settings` holds what the **org** holds as a whole:
the forge plan and the protection of `main` chosen for it,
the board, the release bot, the variables with their values and scopes,
and the secrets by name and scope, never their values.
`pandoscope`'s reconcilers read it directly.
[init-org.md](commands/init-org.md#what-init-org-writes) describes each key.

A repository with `direct_pushes: true` takes direct pushes,
so branch protection and the merge bot leave it out.
The format's authority is `read_plan` in [`src/pandoscope/org/planfile.py`](../../src/pandoscope/org/planfile.py).

### The reconcilers

The reconcile step of `status` and `apply` brings each repository to what the config declares.
`pandoscope` runs four reconcilers of its own, narrowed to the repository, and reads `org.yml` for them:

- the settings: the merge methods, branch deletion on merge, auto-merge,
  and wiki, projects and issues, the same for every repository;
- the rulesets: verified signatures on every branch and protected release tags everywhere,
  and, where `org_settings.protection` is `rulesets`,
  the protection of `main` and the `ci-ok` check on every repository but those with `direct_pushes`;
- the credentials: each variable and secret of `org_settings`,
  at **org** level and as a copy on each private repository its scope admits,
  and the release bot's app on every repository;
- the collaborators: on each private repository that carries `BOT_MERGE_ENABLED`,
  every direct collaborator but the **org**'s owners and its agent is held at triage;
  the agent gets write on every repository once it is an active member of the **org**
  ([The agent's access](#the-agents-access)).

Each prints one line per subject: `OK`, `NOTE`, `FIXED`, `DRIFT`, `MANUAL` or `UNREAD`
([output.md](output.md) says how `status` and `apply` show them).
A secret's material goes from its file under `.secrets/` to the forge, never into a line.
A secret that exists is replaced where its file is newer than the forge's secret, and left alone otherwise:
its value cannot be read, so its file's modification time is compared with the forge's update time.
A secret outside its scope is reported, never deleted.
The defaults' authority is [`src/pandoscope/org/syncdecl.py`](../../src/pandoscope/org/syncdecl.py).

A config repository with its own reconcilers, `scripts/sync-gh-*.sh` and their confs under `scripts/`,
and an `org.yml` without `org_settings`,
keeps them: `status repo` and `apply repo` run its scripts, narrowed to the repository,
with its confs and its secrets directory.
`status org` and `apply org` need `org_settings`, so they always reconcile with `pandoscope`'s own.

### The snapshot

The snapshot records what `apply` acted on for one repository.
`apply` writes it to `snapshot/<name>.yml`, also when a step failed,
with the steps that ran.
The snapshot is committed beside the config,
so the default branch holds the config and the snapshot that matches it.

### Drift

Drift is a difference between the forge and the committed snapshot.
`status` and `apply` both look for it.
A repository created outside these commands is drift.

Drift is a `DRIFT` record where `apply` writes, and a `NOTE` elsewhere.
`apply` writes:

- collaborators, only where the collaborators sync holds roles,
  on a private repository that carries the switch variable;
- every variable and ruleset that the config declares,
  also on a repository that their scope leaves out,
  where the reconcilers delete them;
- a secret, when the forge lacks it.

Nobody can read a secret's value.
A secret therefore gets a `NOTE` with its update time,
and a changed update time is a `NOTE` too.
Where a secret's file is newer than the forge's secret, `apply` replaces it:
the secrets directory decides that, not the snapshot.

### The gates before `apply` writes

`apply` writes nothing until each of these holds:

- The config checkout has no uncommitted changes.
- Its branch holds the newest commit of the default branch.
- The forge equals the committed snapshot in what `apply` would write.
- The caller can read every section of the forge that `apply` writes.
- The token that `gh` uses has the `workflow` scope, when a **stamp** is due.
- The agent's signing key can sign the **stamp**, when a **stamp** is due.
- The pull request's head is the config checked out.
- Every check on that head is green,
  except `pandoscope snapshot`, `merge approval` and `ci-ok`,
  which turn green only after `apply`.
- Every check suite of GitHub Actions on that head has completed.
- The owner approves the plan at a terminal.

The owner's approval at the terminal is the go for writing to the forge.
The pull request's approval comes last, on the head that holds the snapshot,
and is the go for the merge.

The [principal](../glossary/principal.md) may override the checks and the check suites on the head with `--force`.
A head with no check but those three has no override.
No other gate has an override.
[apply-repo.md](commands/apply-repo.md) lists each refusal and what it prints.

### The agent that signs the stamp

The **stamp** commit belongs to the **org**'s agent,
the login that the org file names under `agent`,
never to whoever runs `apply`.
The agent authors it, commits it and signs it:
the commit carries the agent's login and its noreply address on the forge,
and an SSH signature with a key that the forge holds as one of the agent's signing keys.

The owner's device names that key in the git config file `.secrets/agent.gitconfig` of the config checkout,
which [`init org`](commands/init-org.md) writes from `--agent-signing-key`:

```ini
[gpg]
    format = ssh
[user]
    signingkey = /home/owner/.ssh/helper-bot-signing.pub
```

`user.signingkey` takes one of three forms:

- the path of the public key, when its private key is in ssh-agent;
- the path of the private key, with its `.pub` beside it;
- the key itself, as `key::<type> <base64>`.

A path is absolute, or starts with `~`.

The snapshot commit is the agent's too.
`apply` prints its command for the owner to run,
and the command names the same file, the agent's login and its noreply address.
The commit of a new entry is the agent's in the same way:
`init repo` prints its command.

The commit's message lists every input of the **stamp**.
It says what a second **stamp** of the same inputs is expected to match: the tree and the message.
A second **stamp** need not match the author, the committer, the dates or the signature.

### The agent's access

The agent the org file names works as a member of the **org** with write on each repository.
`status org` reads its membership: `OK` when active;
a `MANUAL` line, once for the **org**, while its invitation waits,
naming the command the agent runs with its own account to accept it:
`gh api -X PATCH user/memberships/orgs/<org> -f state=active`;
a `CHANGE` when it is not invited, and `apply org` then invites it as a member.
Once it is an active member, the collaborators reconciler grants it write on every repository.
Where the forge still names the old access when the check reads it right after the grant,
the check says the write was granted in this run, and the read-back after the run says whether it took.
Until then, a repository's check reads the missing write as waiting on the membership,
said once for the **org** instead of a `MISSING` line per repository.
An invitation to a repository that the agent has not accepted is `MANUAL`, naming the command it runs.

### The release bot

Every **stamped** workflow mints its token from the **org**'s release-bot GitHub App.
`init org` writes only the app's wanted name into `org.yml`.
`pandoscope apply org` creates the app through GitHub's app-manifest flow,
as the first of its writes once the plan is approved;
it keeps the app's private key in the secrets directory,
and writes the app's slug and client ID into `org.yml`.
[apply-org.md](commands/apply-org.md#the-release-bot) describes each step.

The flow's steps have these reasons:

- GitHub sends the browser back to the **org**'s own apps page, and you paste that address.
  No local server listens, so no other local process can end the flow or take it over.
- The command exchanges the code in one HTTPS request of its own,
  so the code never shows in the process list that other local users can read.
- The flow's state alone cannot prove that a code is this flow's,
  so the command checks the app the code gives before it keeps anything.
- The slug and client ID end up in a conf that the credentials sync sources,
  so both must have GitHub's shapes before anything is written.

Installing an app on an **org** has no API,
so the command opens the app's install page as the flow's last step.

## The flow

A new member repository goes from an entry to the forge in these steps:

1. Run `pandoscope init repo --meta META`.
   It asks what the flags leave open, shows what the repository would get,
   and writes the entry into `org.yml`.
   Its last line is the `apply` command to run.
2. Commit the entry on a branch with the command that `init repo` prints, and open the config pull request.
   The commit is the agent's, signed.
   The branch follows the config repository's branch pattern,
   and the pull request's body references its ticket with one of that repository's keywords.
   Both are in its `.github/reference-keywords.json`, and `init repo` prints them.
   Wait until its checks are green.
3. Run `pandoscope status repo NAME --meta META`.
   It shows what `apply` would do, and any drift, and changes nothing.
4. From the config pull request's branch, the owner runs `pandoscope apply repo NAME --meta META`,
   and approves its plan at the terminal.
   It creates the repository, **stamps** it, reconciles it and checks it.
5. `apply` writes the snapshot and prints the commands that commit it onto the same branch, with a prepared message.
   Run them: the commit is the agent's, signed, as the **stamp** is.
6. An approver approves the pull request that `apply` names on its last line,
   now that its head holds the snapshot.
   The pull request then merges.
   The default branch then holds the config and the snapshot that matches it.

The check `pandoscope snapshot` holds the pull request until step 5:
it passes once the pull request carries the snapshot that `apply` took of its newest config,
for each entry it adds or changes.
So the pull request does not merge before `apply` has run.
[status-snapshot.md](commands/status-snapshot.md) says what it checks.

A rerun from the same config pull request's branch resumes where the last run stopped.

A snapshot can come without a config change:
from a refusal on drift, or from a run with only notes.
While the config pull request is open, that snapshot goes onto its branch.
Once the config has merged, the snapshot goes into a pull request of its own,
on a branch that follows the config repository's branch pattern.

## The first setup of an org

The **org** exists on the forge, and its owner runs the first setup:

1. Run `pandoscope init org ORG --meta DIR` with a new directory.
   It asks the forge plan and how `main` is protected,
   writes the first `org.yml`, and lays out one empty file per secret in `DIR/.secrets`.
   It names each file's path and purpose.
2. Put each secret's material into its file.
3. Run `pandoscope status org --meta DIR`.
   It shows what `apply` would create and set, the secret files still empty,
   and what the plan cannot hold, and changes nothing.
4. Run `pandoscope apply org --meta DIR` at a terminal, and approve its plan.
   This first run is the bootstrap: `DIR` is no git checkout,
   so it asks for the approval at the terminal and checks no pull request.
   It creates the release bot, the board and the config repository `meta` first,
   commits `org.yml` into `meta` as the agent's signed commit,
   then sets the **org**'s variables and secrets and creates, **stamps** and reconciles every other repository.
   It commits the first snapshots into `meta` the same way.
5. Clone `meta`, move `DIR/.secrets` into the clone, and run every later `status org` and `apply org` from it.

From then on, a change to the whole **org** goes through a config pull request, as a new member repository does:
commit the change to `org.yml` on a branch, open the pull request,
and run `pandoscope apply org --meta META` from that branch.
`apply org` refuses on drift anywhere in the **org**, writes the snapshots of what it found,
and asks to commit them before it runs again.
[apply-org.md](commands/apply-org.md) describes each step.
