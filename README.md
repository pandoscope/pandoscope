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

Compose the session-time reinset from a SessionStart hook
([skills#179](https://github.com/pandoscope/skills/issues/179),
[skills#195](https://github.com/pandoscope/skills/issues/195),
[waybill#1](https://github.com/pandoscope/waybill/issues/1)). The
composer detects the harness facts. It reads the waybill order. It
writes the answers file at `$REINSET_ANSWERS` (default
`~/.claude/reinset/<session_id>.yml`). It renders `~/.claude/CLAUDE.md`
from the role's profile. The package ships profiles under
`src/pandoscope/reinset/profiles/`. The composer prefers a same-named
file under `meta/reinset/profiles/` in the session root; that file
replaces the shipped one whole.

The order is the only receiver. The Routine fires when a pull request
opens on the waybill repository from a branch `order/<name>`. The
harness sets `CCR_TRIGGER_REPO` and `CCR_TRIGGER_HEAD_REF` in the
environment. It also checks out the pull request head. The checkout
puts `waybill/orders/<name>.yml` on disk.
That file names the role, the pass, the model tier, the subject and the tickets.
The subject is the issue or the pull request under work, as `owner/repo#n`.
The composer reads that file and sets the role.
For a reviewer it appends the review task to `CLAUDE.md`.
The task is the whole of `skills/original/thread-ledger/review/<pass>.md`.
The composer renders it as a Jinja template from the order and the pull request's clone.
An undefined variable is a composer error.
Before rendering,
the composer switches that clone to the review branch `claude/review-<pass>-<model_tier>-<code><n>` at the pull request head.
It renders `findings.schema.json`, beside the pass file, as the variable `findings_contract`.
A pass file that uses the variable `candidates` gets the hits of the prose check on the lines the pull request adds, or `none`.
The prose check is `skills/original/writing-prose/check.sh`.
The composer runs the check.
The reviewer never runs it.
For an implementer it appends the implementer task:
the pass file `src/pandoscope/reinset/tasks/implementer/<pass>.md.j2`,
rendered as a Jinja template from the order and the subject's clone.
A pass reads only its own file.
The pass `build` makes a first build on an issue,
with the tickets and the branch `claude/<code><n>-implement-<step>` from the order's base.
The pass `fix` makes a fix round on a pull request,
with the pull request's branch
and the open entries that it owns in the disposition files under `waybill/dispositions/`.
The composer reads the subject from the clone of its repository:
a ref `refs/pull/<n>/head` makes it a pull request.
A build on a pull request is a composer error, and so is a fix round on an issue.
Until pandoscope/pandoscope#66 replaces it, the table `WORKS_ON_A_PULL_REQUEST` in `src/pandoscope/reinset/implement.py` says which subject a pass takes,
so a new pass needs its pass file and its line in that table.
The implementer profile carries the rules that hold for every pass,
and a rule of one pass stands in that pass's file alone.
Without an order, an environment role or a role line the session has no role:
the composer installs nothing, deletes the hooks file and renders the `# No role` reply.
The Routine's saved prompt is one orientation sentence.
Every Routine saves the same sentence. It tells
the model that the hooks composed its role and task into `CLAUDE.md`.
Never run the composer from a model turn: the hook is the caller.

A profile lists the memory stores of its role as `stores: {required: [...], optional: [...]}`
([meta#209](https://github.com/pandoscope/meta/issues/209)).
A store is present when its variable, such as `SESSION_MEMORY_URL`, is set
and the session root holds a clone under the name of the repository that the variable names.
The composer refuses a role whose required store is not present, and names the store;
the session then has no role.
A missing optional store refuses nothing: each consumer of that store says once that it is off.

The composer installs the role's bundle.
It copies each skill that the profile names into `~/.claude/skills`.
It looks in `meta/reinset/skills/<name>` first,
then in the skills clone's `original/` and `derived/`,
then in a clone's vendored `.agents/skills/<name>`.
Each copy carries a marker file.
The next pass replaces a marked copy whole.
The composer refuses a directory without the marker.
It removes marked skills that the role no longer names.
It then renders the profile's hooks to `$REINSET_HOOKS` (default `~/.claude/reinset/hooks.json`).
The CLI captures hook registration at startup,
so the environment registers one dispatcher per event.
The dispatcher reads this file at every fire.

The composer writes the following keys to the answers file:
`detected` (harness facts),
`resolved` (harness, environment, role, principal, model; the role null without an order),
`order` (path, role, pass, model tier, subject, tickets; null without an order),
`errors`,
`installed` (the skills the role's bundle copied)
and `hooks` (the hooks rendered to `$REINSET_HOOKS`).

The composer validates the order against a strict schema
(`src/pandoscope/reinset/schemas/order.json`). The schema rejects
unknown keys. It requires `role`, `reviewer` or `implementer`.
The principal starts an orchestrator,
and a probe is started from within a session,
so neither has an order.
It requires `id` to equal the file
name. It takes `subject` as `owner/repo#n`. It takes `tickets`
as a list of the same form. It takes `checkouts` as a map from
`owner/repo` to a ref.
It requires `model_tier` on every order, in lowercase letters and digits only.
It requires `pass` on every order, in lowercase.
The pass names its role's pass file,
and the composer fails a pass without one.
An order that fits the schema must also fit its role's name pattern,
which the table `PATTERNS` in `src/pandoscope/reinset/order_name.py` states,
as `review_spec-fidelity_opus_pando58_1` for a reviewer
and `implement_build_opus_pando57_1` for an implementer.
An underscore separates the parts, and a hyphen stands only inside a part,
so the pass `prose-opus` on the tier `sonnet` reads one way only.
The subject's part, as `pando58`, is its repository's shortcode as written, then its number.
The shortcodes have one source, the waybill's `shortcodes.json`.
It maps each shortcode to its repository, in the format the thread ledger reads.
The schema `src/pandoscope/reinset/schemas/shortcodes.json` states its shape:
how a shortcode and a repository are written,
where the map stands, and which keys are comments.
The loader in `src/pandoscope/reinset/order.py` adds the two rules that a schema cannot state:
two shortcodes for one repository are an error, and so is a key written twice.
The last part is the step: it counts from 1, and a repeat run of a step takes a letter from `b`.
A name that disagrees with a field fails, and the error names the part.
A name that begins with `review` or `implement` needs the role of that pattern.
When the order does not validate against the schema,
the composer reports an error that names every violated field.
The session therefore never runs on a half-read order.

```sh
SESSION_ROOT=/home/user pandoscope compose
```

### `pandoscope order check FILE...`

Validate waybill order files against the schema that the composer
uses, and against the name patterns.
The shortcodes come from `shortcodes.json` beside the `orders/` folder,
and a missing shortcodes file fails every order.
So does a second shortcode map anywhere in the waybill,
such as another `shortcodes.json` or a `repo-codes.json`.
The command prints every violation with its field. It exits 1
when any file fails. Waybill's pull request checks run it. A broken
order therefore turns red before anyone fires on it.

### `pandoscope shortcodes check FILE`

Check a shortcode map alone, without an order:
the waybill's `shortcodes.json`, or a candidate under another name that is to replace it.
The command runs the schema,
and the loader's check for two shortcodes of one repository and for a key written twice.
It then runs the guard against a second map in the file's folder, with `FILE` as the one source.
It prints each failure with the file name and exits 1.

### `pandoscope org init ORG`

Create an [org](docs/glossary/org.md)'s repos,
[stamp](docs/glossary/template-stamp.md) them,
and seed them with the reconcilers of a meta checkout.

```sh
pandoscope org init my-org \
  --project my-app --description "My app." \
  --approver pando-genet \
  --meta ~/src/meta \
  --release-bot-app my-release-bot --release-bot-client-id Iv23... \
  --dry-run
```

Without `--plan`, the repo plan is the default one:
`meta`, the project's code repo, the [memory repos](docs/glossary/memory-repo.md)
and `waybill`, all private.
`session-memory` and `waybill` take direct pushes,
so branch protection and the merge bot leave them out.
`waybill` is created with a README and is not **stamped**.

`--plan FILE` reads the plan from a file instead,
which replaces `--project`, `--description` and `--approver`.
The file lists one entry per repo,
so an **org** can hold several code repos,
only the **memory repos** it uses,
and repo names of its own.
It lives in the **org**'s meta repo as `org.yml`.
A plan file that does not list every repository of the **org**'s live listing is refused.
`pandoscope org plan ORG --project … --description … --approver …` prints the default plan as such a file,
to edit and commit:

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

Each entry's `kind` says how its repo is made:
`code` and `docs` repos are **stamped** as projects,
a `store` repo is **stamped** from the subtemplate its `store` field names,
and a `plain` repo is created with a README and not **stamped**.
The format's authority is `read_plan` in [`src/pandoscope/org/planfile.py`](src/pandoscope/org/planfile.py).
The credentials step sets `SESSION_MEMORY_REPO` to the session-memory repo's name,
and leaves it out when the plan has none.

The command runs these phases in order:

1. **Create** every planned repo the **org** does not hold yet (`gh repo create`).
2. **Stamp** every planned repo that carries no **stamp** yet,
   and push the **stamp** as the first commit on `main`.
3. **Reconcile** by running meta's `scripts/sync-gh-*.sh` against the **org**:
   settings, rulesets, Actions credentials, then collaborators.

**Stamping** comes before reconciling,
because the rulesets protect `main` and the **stamp** is a direct push to it.

The reconcilers read confs written for the new **org**.
Settings, rulesets and collaborators reuse meta's own confs.
Their `ORG=` line names the new **org**,
and the rulesets' `except:` scopes name the plan's direct-push repos.
The settings conf also makes `main` the default branch of every planned repo.
The credentials conf is generated from the flags,
because every value in meta's copy belongs to the pandoscope **org**.
Without `--release-bot-app` the credentials step is skipped.

The **org** variable `PROJECT_BOARD_URL` records the **org**'s project board,
the one the add-to-project workflow files into.
`--board-url` sets it.
Without the flag, the command keeps a recorded board.
With none recorded, it adopts the **org**'s only open project,
or creates one titled after the **org** when there is none.
Several open projects and no record stop the run with a list to pass `--board-url` from.
The command then records the board in the variable, with or without a release bot,
and leaves a variable that already holds it alone;
a dry run says it would set it.
The `board:` line says how the board was found, adopted, created or given.

Generated confs, reconciler state and the secret material live in `--secrets`,
by default `<meta>/.secrets/orgs/<org>`, which meta gitignores.
The first run lays out an empty placeholder file per secret there.
Fill them, then run the command again.

`--dry-run` creates and **stamps** nothing and passes `--dry-run` to every reconciler.
The command exits 1 while any reconciler reports DRIFT or MANUAL lines.
It is safe to re-run: existing repos and **stamps** are left alone.

The host needs `jq`, bash 4.4 or newer, `prek`,
and `gh` authenticated as an **org** owner with the `repo`, `admin:org` and `project` scopes.
Installing the release-bot app on the **org** is a manual step the run reports.

### `pandoscope org sync ORG`

Bring an **org** that `org init` set up to its org file,
for example after a new entry landed in it.

```sh
pandoscope org sync my-org --meta ~/src/meta \
  --release-bot-app my-release-bot --release-bot-client-id Iv23... \
  --dry-run
```

The org file is `--plan`, by default `org.yml` in the meta checkout,
and it must name the agent login its sessions act as under `agent`.
It refuses an org file that does not list every repository of the **org**'s live listing,
so no command reads a partial file as the whole **org**.
The command runs every entry's per-repo steps without their reconcile step,
then each reconciler once for the whole **org**, as `org init` does,
then the check for every repo.
It is `org init` without what only a first setup does:
it keeps the **org**'s board but creates none,
and it refuses a `--secrets` directory that does not exist,
because `org init` seeds the one it finds missing.
It exits 1 while any reconciler reports DRIFT or MANUAL lines,
a check reports MISSING, or a step fails.
A dry run reports a planned repo that does not exist yet as
`reconcile would reconcile (the repo does not exist yet)`,
and a reconciler's `converged` then covers only the repos that exist, and says so.
A repo whose steps fail ends the run before the next repo and the reconcile,
because the reconcile would protect a `main` its **stamp** has yet to reach.

### `pandoscope init repo --meta META`

A wizard for a new member repository of an **org** whose config runs:
its entry in `org.yml` at the root of the **org**'s config checkout (`--meta`),
and the reconcilers' confs under `scripts/` there, used unchanged.
It changes nothing on the forge.

```sh
pandoscope init repo --meta ~/src/meta --name lean --kind code \
  --purpose "A trial project." --private
```

It asks only what the flags and the org file leave open:
the name, kind, purpose and visibility, and the agent login when the org file names none.
An **org** without an `org.yml` gets a first one that lists every repository of its live listing,
with each field the forge does not hold asked on one screen;
the purposes asked there go into `org.yml` only,
and setting the repositories' descriptions on the forge is a separate step.
Its last screen shows the entry itself first, each field with where it came from (a flag, or asked),
then what the repository would get from the config as it stands:
each setting, variable, secret file (present or missing, never read),
protection rule, collaborator rule and app, with the conf entry it comes from;
what siblings of the same kind get that it does not;
the template ref, the commit it resolves to and every **stamp** answer, defaults included
(a default that only the **stamp** can compute is said to be computed then, never shown as its template source);
the agent's access and what grants it; the person's steps and the notes.
It asks for one confirmation of that screen, and only then writes the entry into `org.yml`,
keeping the file's comments and order;
without a terminal it shows the screen and writes nothing.
Its last line is the `apply` command to run
from the branch of the entry's config pull request, once an approver approved it.

### `pandoscope status repo NAME --meta META`

How a member repository stands against its config.
It never changes anything, neither on the forge nor in local files.
Its first line names the **org**, the config commit
(and says when the entry is not committed yet) and the grade:
`verified` when it read the forge in this run;
`not verified` when it read only part of it, naming what it could not read
(a section the caller may not read, or a reconciler whose read was refused, each an `UNREAD` line that nobody has to act on;
the reconcilers print their own refused reads as `UNREAD`,
and `status` and `apply` refuse a config whose `scripts/lib/scope.sh` does not declare `SYNC_REPOS_CONTRACT=2`);
`as of the snapshot` when it could not, naming the snapshot's commit and when it was taken;
`unknown` without a snapshot, or when config or snapshot changed since the last `apply`.
Then one line per record: what `apply` would do, step by step,
drift of the forge from the committed snapshot
(`DRIFT` where `apply` writes, `NOTE` elsewhere;
it writes collaborators only where the collaborators sync holds roles,
on a private repository that carries the switch variable,
every variable and ruleset the confs declare, also on a repository their scope leaves out,
where the reconcilers delete them,
and of a secret only one live lacks: a changed update time is a `NOTE`),
and a `NOTE` per secret with its update time, since a secret's value cannot be read.
It compares the forge with the committed snapshot,
and says when the working tree holds a newer one that waits to be committed.
A repository the caller does not see is reported as
`absent in the snapshot; not visible to <caller> (absent, or private and unreadable); config declares it`,
or, for an owner of the **org**, who sees every repository of it, as absent;
followed by what `apply` would do.
Where a **stamp** is due and the token `gh` uses lacks the `workflow` scope its push needs,
the first commit step is a `MANUAL` line for the owner that names `gh auth refresh -h github.com -s workflow`.
Run from a config checkout without `org.yml`, as on the default branch before the first config pull request merges,
`status` and `apply` refuse and name the branch of each open pull request that adds it.

### `pandoscope apply repo NAME --meta META`

The only command that writes to the forge, run at the owner's terminal
from the branch of the config pull request, before the merge.
It refuses a config checkout with uncommitted changes (naming the snapshot when that is the only one),
and a branch that lacks the newest commit of the default branch;
it prints the config commit it applies, the branch and its pull request.
It refuses, before any write, when the forge differs from the committed snapshot
`snapshot/<name>.yml` in what it would write;
the refusal updates the snapshot and prints the drift, ready to review and commit.
A repository created outside the tool is such drift.
A section of the forge the caller may not read is an `UNREAD` line, as in `status`,
and the run exits 3 when nothing else is wrong;
it refuses before any write, with exit 3, when that section is one it writes.
Then it shows the plan, one line per change, each deletion a `DELETE` line of its own.
A plan whose **stamp** the token `gh` uses may not push (no `workflow` scope) is refused before any write.
It writes nothing until the pull request's head is the config checked out
and every check on it is green, the merge-approval check among them
(each check run and each status, several of one name too)
(the snapshot gate, which turns green only after `apply`, is left out);
the principal may override the checks with `--force`, which names each check it overrode
and never reaches a reconciler.
Then it asks for approval at a terminal,
and without one it stops after the plan and says approval is needed.
The run creates the repository, **stamps** `main`'s first commit at the full commit
`--template-ref` resolves to (the **stamp** passes its own hooks first),
reconciles it with meta's own scripts, confs and secrets directory
narrowed with `SYNC_REPOS=only:<name>`,
and checks it.
A secret that is missing is set; one that exists is left alone.

The **stamp** commit is authored, committed and signed by the **org**'s agent,
the `agent` the org file names, never by whoever runs `apply`:
its login and its noreply address on the forge, and an SSH signature
with a key the forge holds as one of the agent's signing keys.
The owner's device names that key in the git config file `.secrets/agent.gitconfig`
of the config checkout, which git ignores there:

```ini
[gpg]
    format = ssh
[user]
    signingkey = /home/owner/.ssh/helper-bot-signing.pub
```

`user.signingkey` is an absolute path (or one under `~`) of the public key,
its private key in ssh-agent, or of the private key with its `.pub` beside it,
or the key itself as `key::<type> <base64>`.
Before the approval, `apply` refuses a plan with a **stamp**
when that file is missing, signs with anything but SSH,
names a key that is not one of the agent's signing keys on the forge,
names a key that cannot make a trial signature (its private key not in ssh-agent),
or when `GIT_AUTHOR_*` or `GIT_COMMITTER_*` in the environment would name someone else;
each refusal names what to set up.
It shows the plan, then the refusal, and exits 1, with or without a terminal.
The commit is pushed only when it carries the agent's name and a signature.
Its message lists every input of the **stamp**, and says what a second **stamp**
of the same inputs is expected to match: the tree and the message;
author, committer, dates and signature are each run's own.

It ends by writing the snapshot of what it acted on, also when a step failed,
with the steps that ran, and prints the commands that commit it onto the same branch
with a prepared message; its last line names the pull request to merge,
so the default branch gets the config and the snapshot that matches it.
A snapshot without a config change (a refusal on drift, a run with only notes)
goes onto the config pull request's branch while that pull request is open,
and in a pull request of its own once the config has merged,
on a branch that follows the config repository's branch pattern.
A rerun from the same config pull request's branch resumes where the last run stopped.

`status` and `apply` share their exit codes:
0 verified equal, notes allowed;
1 a difference, or someone has to act (`CHANGE`, `DELETE`, `MISSING`, `MANUAL`, `DRIFT`, a skipped or failed step, approval needed);
2 refused input;
3 nothing known to differ, but not verified against the forge, or only part of it read.
A limit of the forge's plan that nobody can change, such as rulesets or `allow_auto_merge` on a private repository under GitHub Free, is a `NOTE`.
After the reconcile, `apply` compares the forge with every setting a reconciler reported fixed;
one the forge did not take is `DRIFT`, not done.
Both take `--json`: one JSON record per line with `what`, `state`, `text`, `desired`, `observed`, `grade` and `who` can act;
a change that waits on the owner's approval is the owner's.
They refuse `--secrets`, `--release-bot-app`, `--release-bot-client-id` and `--board-url`:
the **org**'s own settings files name all of that.
A repository with a config file of its own (`pandoscope.yml`) is a standalone repository,
refused until pandoscope/pandoscope#79.

More commands land as the tool grows.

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
