# `pandoscope apply org --meta DIR`

```text
pandoscope apply org --meta DIR [--json] [--workdir DIR] [--as LOGIN]
```

The only org command that writes to the forge.
It brings a whole [org](../../glossary/org.md) to its `org.yml`:
the org section first, then every repository of the file,
each with the same steps as [`apply repo`](apply-repo.md).
The owner runs it at a terminal.

`DIR` is a checkout of the **org**'s config repository, on the branch of a config pull request;
on the **org**'s first run it is the directory that [`init org`](init-org.md) wrote, which is no git checkout:
that run is [the bootstrap](#the-bootstrap).
While no `snapshot/org.yml` is committed, a checkout on `main` [finishes the bootstrap](#finishing-the-bootstrap).

## The account it acts as

Its first line names the account it acts as and the account its commits carry,
as [`init org`](init-org.md#the-account-it-acts-as) chooses and checks it.
The token must hold the `repo`, `admin:org` and `workflow` scopes:
the **org**'s variables and secrets need the second, the **stamps**' workflow files the third.
A plan that finds or creates the board, which `org.yml` names without its URL, needs the `project` scope as well;
without it, `apply org` refuses before any write.

## What `apply org` does, in order

1. From a checkout, it refuses uncommitted changes and a branch that lacks the newest commit of the default branch,
   then prints the config commit it applies, the branch and its pull request.
   On the bootstrap it says so on this line instead.
2. It reads the **org** and prints the line that names its forge plan,
   the recorded protection of `main` with the plan it was chosen for, and the config,
   as [`status org`](status-org.md)'s second line does, before any refusal.
   It reads each repository as `status org` does,
   reconciled dry by `pandoscope`'s own reconcilers on what `org.yml` declares.
3. It refuses, before any write, on [drift](../README.md#drift) anywhere in the **org**:
   of the **org** from `snapshot/org.yml`, or of any repository from `snapshot/<repo>.yml`,
   whether or not this run would write it.
   The refusal updates the snapshots with what the forge holds,
   and prints the drift and the commands that commit the snapshots, ready to review.
   Before the **org**'s first snapshot is committed nothing is drift:
   each repository says once that it has no snapshot yet.
4. It shows the plan: the **org**'s lines first, then each repository's.
   The forge plan's limits are said once for the **org**, with the repositories they hold for.
5. It refuses, before any write, a plan whose **stamps** the token may not push,
   or whose commits the agent cannot sign, as `apply repo` refuses them.
6. From a checkout, it writes nothing until every check on the config pull request's head is green,
   as `apply repo` waits for them; `apply org` has no `--force`.
   This refusal, as each one above, stands under the first lines, before the plan it refuses.
7. Above the approval it prints a summary:
   how many creations, changes and deletions the plan makes, and every `DELETE` line again.
   It asks once for the whole plan.
   Without a deletion, type `yes`; with deletions, type their number.
   Without a terminal it stops after the plan, and says approval is needed.
8. It writes, in this order:
   - [the release bot](#the-release-bot), where `org.yml` names one that does not exist yet;
   - the board, which it creates where the **org** has none, and records in `PROJECT_BOARD_URL`;
   - the agent's invitation to the **org**, where it is not invited;
   - on the bootstrap, `meta` and its first config commit;
   - the **org**'s variables and secrets: each one the **org** lacks or holds otherwise is set,
     and a secret the **org** holds already is replaced where its file is newer than the forge's secret,
     and else left alone;
   - every repository, in the order of `org.yml`, with the steps of `apply repo`.
9. It reads back every write: a variable, secret or setting that the forge did not take is `DRIFT`, not `DONE`;
   so is a replaced secret whose update time the forge still names as before.
   After a repository's writes it reconciles that repository again, dry:
   a fix of a setting, variable, secret, ruleset, collaborator or app coverage
   that the dry run would still make did not take, and is `DRIFT`.
   Its result says the forge plan's limits once, as the plan does.
10. A step that fails stops the run, and a `SKIPPED` line names the repositories it did not reach.
11. It writes `snapshot/org.yml` and each `snapshot/<repo>.yml`.
    From a checkout, it prints the commands that commit them onto the config pull request's branch,
    as the agent, signed; where the run recorded the release bot or the board in `org.yml`,
    the command that commits `org.yml` comes first.

## Secrets

A secret whose file in `DIR/.secrets` is empty stops nothing.
The run writes everything else, says once that the secret's file is `MISSING`,
naming the file and its purpose, and exits 1.
Put the material into the file, and run `apply org` again to set it.

A secret's value cannot be read, so a secret that exists is compared by time:
where its file was changed after the forge's secret was last updated,
the plan has a `CHANGE` line for it, and `apply org` replaces it from the file after the approval,
at **org** level and on each repository that carries a copy.
A file not newer leaves the secret alone.
To rotate a secret, put the new material into its file and run `apply org`.
The material goes to the forge on standard input, never on a command line or into a line.
A secret on a repository outside its scope is reported, never deleted: delete it on the forge by hand.

## The release bot

Where `org.yml` names the release bot's app without a slug,
and no app of that name is installed on the **org**,
`apply org` creates it through GitHub's app-manifest flow, first among its writes:

1. It opens a local page in the browser that sends the app's manifest to GitHub,
   which asks for exactly the permissions of `org_settings.release_bot.permissions`.
2. On GitHub, check that the page creates the app for the **org**, then confirm.
3. GitHub opens the **org**'s apps page with a code in its address: paste that address at the terminal.
   It is not shown.
4. The command exchanges the code for the app's credentials,
   checks that the app is the **org**'s, carries the wanted name and exactly those permissions,
   besides the `metadata: read` GitHub gives every app,
   keeps its private key as `DIR/.secrets/RELEASE_BOT_PRIVATE_KEY.pem`,
   and writes the app's slug and client ID into `org.yml`, its comments and order kept.
5. It opens the app's install page: install it on all repositories.

An app of that name that is installed but not recorded in `org.yml` is not created again:
[`status org`](status-org.md) says to record it.
A run that stops after GitHub created the app says where the app is and what to do with it.

An app's permissions live in two places.
The app holds what it requests.
Its installation in the **org** holds what an owner of the **org** has accepted of that,
and every token of the release bot asks against the installation's.
When the app requests more, the installation keeps the old set until an owner accepts the new one.
So a permission takes two steps: set it on the app, then accept it on the installation.

Where `org.yml` records the app, `apply org` reads its permissions from GitHub, as the account it acts as.
For each permission that the app lacks or holds below the level `org.yml` names,
it prints on stderr the permission and the level to set, as GitHub's settings page names them,
or as `org.yml` writes a name whose label [pandoscope](../../glossary/pandoscope.md) does not know,
the link to the app's permissions page,
that an owner of the **org** then accepts the new permissions on the installation, with the link to the **org**'s installed apps,
and that the next run checks again.
Where GitHub does not answer for the app, or answers with anything that names no permissions,
`apply org` says on stderr in one line that it could not check, and why.

Where it has read the app, `apply org` reads the **org**'s app installations
(`GET /orgs/<org>/installations`) and the release bot's among them.
For each permission that the app holds at the level `org.yml` names but the installation does not,
it prints on stderr that the change waits for acceptance:
the permission, the level, and that an owner of the **org** accepts it on the release bot's entry
in the **org**'s installed apps, with the link, and that the next run checks again.
A permission the app itself lacks appears only in the block above, which names both steps.
Where the **org** has no installation of the release bot, one line says so, with the same link.
Where GitHub does not answer for the installations, or answers with anything that cannot be read as
the release bot's installation and its permissions, one line says that it could not check, and why.

No API changes an app's permissions or accepts them, so both stay a person's steps.
Whatever `apply org` says of them, the run goes on, and exits as it would otherwise.

## The bootstrap

The **org**'s first run goes from the directory that `init org` wrote.
It applies when no config repository of the **org** holds `org.yml` yet,
and is refused, naming the clone to make, once `meta` holds it.
The approval at the terminal is its only gate: there is no pull request to check.

After the release bot and the board, it creates `meta` and **stamps** it as the agent, signed.
It then commits `org.yml`, the `.gitignore` line that keeps `.secrets/` out of git,
and `.github/workflows/snapshot.yml` into `meta`, as the agent's signed commit, and pushes it to `main`.
That workflow is the snapshot check: on every pull request its job `pandoscope snapshot` checks out the head
with the whole history and runs `pandoscope status snapshot --meta .`, so a config pull request stays red
until it carries its snapshots. It installs `pandoscope` from its repository on GitHub, pinned to what the running tool
was installed from: the commit of a git install, the commit a local checkout has out, or else the release of its version.
The first line of the plan names the pin.
Then the **org**'s variables and secrets, and every other repository.
At the end it commits the first snapshots into `meta` the same way.
Where `meta` exists already and its `main` [lacks the stamp its entry declares](status-repo.md#the-stamp-of-a-main-with-commits),
neither commit is made and `meta` is not written to:
a `SKIPPED` line of the plan and of the result says so, and the rest of the **org** is written all the same.
Once `meta` holds its stamp, `apply org` from `DIR` again commits the config and the first snapshots.
Nothing under `DIR/.secrets` is ever committed.
A snapshot commit's message counts the run's lines by state and names what each is about,
never their texts, which may name paths on the owner's device.
When that commit fails, one line names the hooks that refused it,
and the next `apply org` from the clone's `main` [finishes the bootstrap](#finishing-the-bootstrap).

Its last line names the clone to make:
move `DIR/.secrets` into a clone of `meta`, and run every later command from that clone.
It gives the exact command, which clones over HTTPS with the token `gh` holds for the account the run acted as,
whichever account `gh` has active and whatever credential helper git has:
the agent's account has no access to the **org**'s repositories until it is a member with write.

## Finishing the bootstrap

A bootstrap that stopped before its first snapshots were committed leaves `meta` holding `org.yml` but no `snapshot/org.yml`.
Run `apply org` from a clone of `meta` on `main` then, with no pull request open for it:
its first line says that it finishes the bootstrap, because no snapshot is committed yet.
As on the bootstrap, the approval at the terminal is its only gate, with no pull-request checks,
and it commits the first snapshots onto `main` of the clone, as the agent's signed commit, and pushes them.
Where `meta`'s `main` [lacks its stamp](status-repo.md#the-stamp-of-a-main-with-commits),
it neither writes nor commits them: a `SKIPPED` line says so.
The clone's `main` must be the forge's: a `main` with commits the forge lacks is refused,
since its config would reach live unchecked.
Once `snapshot/org.yml` is committed, every run goes through a config pull request again.

## What `apply org` refuses

It refuses what [`status org`](status-org.md#what-status-org-refuses) refuses,
and each refusal of the steps above.
