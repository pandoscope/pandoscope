# `pandoscope apply org --meta DIR`

```text
pandoscope apply org --meta DIR [--patch | --staged] [--json] [--workdir DIR] [--as LOGIN]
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
   With [`--patch` or `--staged`](#applying-a-part-of-the-plan) it leaves the changes under `snapshot/` alone.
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

## Applying a part of the plan

By default the owner approves the whole plan.
`--patch` applies a part of it, chosen in the snapshots:

1. After the refusals above, and only at a terminal,
   it writes the snapshots as they would be after the run into the working tree of `DIR`:
   `snapshot/org.yml` and each `snapshot/<repo>.yml`.
   Each change of the plan is a line or a block of lines in them:
   a variable, a secret, a setting, a ruleset, a collaborator,
   a repository's `present: true`, and its stamp as the line `- first commit stamped` of `taken.steps`.
   A secret the run sets, on the **org** or on a repository, reads `updated_at: set by this run`:
   the forge gives its update time only once it is set.
2. It runs `git add -p` on them: stage the changes to apply.
3. It reads the staged changes back, and refuses, before any write, a selection that does not hang together:
   a value staged in part, a staged change the plan does not make,
   a created repository without its stamp,
   anything of a repository without the repository,
   a part of a created repository, which is reconciled whole,
   and an **org**-level variable or secret scoped to repositories without those the run creates
   that its **org**-level copy reaches: the public ones an `except:` scope admits.
   Each refusal names the file, the section and the key; the selection stays staged.
4. It shows the plan cut to the staged changes, asks the one approval for it, and writes exactly it.
   A change no snapshot shows cannot be chosen, and a `NOTE` names it:
   the agent's invitation to the **org**, a board adopted into `org.yml`, a managed app's coverage of a repository.
   `apply org` without `--patch` writes them.
5. It resets what was left unstaged, and writes the snapshots of what the forge holds after the run,
   so the snapshot commit records what was applied.

`--staged` does the same with a selection staged by other means, an editor or a GUI.
Where nothing is staged under `snapshot/` yet, it writes the planned snapshots and stops:
stage the parts to apply, then run `apply org --staged` again.

Neither runs on [the bootstrap](#the-bootstrap) or [its finish](#finishing-the-bootstrap):
with no `snapshot/org.yml` committed, there is nothing to diff against.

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

1. It opens a local page in the browser that sends the app's manifest to GitHub.
2. On GitHub, check that the page creates the app for the **org**, then confirm.
3. GitHub opens the **org**'s apps page with a code in its address: paste that address at the terminal.
   It is not shown.
4. The command exchanges the code for the app's credentials,
   checks that the app is the **org**'s, carries the wanted name and exactly the release bot's permissions,
   keeps its private key as `DIR/.secrets/RELEASE_BOT_PRIVATE_KEY.pem`,
   and writes the app's slug and client ID into `org.yml`, its comments and order kept.
5. It opens the app's install page: install it on all repositories.

An app of that name that is installed but not recorded in `org.yml` is not created again:
[`status org`](status-org.md) says to record it.
A run that stops after GitHub created the app says where the app is and what to do with it.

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
The clone's `main` must be the forge's: a `main` with commits the forge lacks is refused,
since its config would reach live unchecked.
Once `snapshot/org.yml` is committed, every run goes through a config pull request again.

## What `apply org` refuses

It refuses what [`status org`](status-org.md#what-status-org-refuses) refuses,
and each refusal of the steps above.
