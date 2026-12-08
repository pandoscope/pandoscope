# `pandoscope compose`

`pandoscope compose` is the [Pandoscope](glossary/pandoscope.md) command
that gives an [agent session](glossary/agent-session.md) its role when the session starts.
It works out which role the session has,
writes that role's instructions and task to `~/.claude/CLAUDE.md`,
and installs the role's skills and hooks.
This is the session-time part of the [reinset](glossary/reinset.md).

## How a session calls it

A SessionStart hook runs the command, which takes no arguments:

```sh
SESSION_ROOT=/home/user pandoscope compose
```

`SESSION_ROOT` is the directory that holds the session's clones.
Never run the composer from a model turn: the hook is the caller.

The saved prompt of a Routine is one orientation sentence,
and every Routine saves the same sentence.
It tells the model that the hooks composed its role and task into `CLAUDE.md`.

## Where the role comes from

A session that a Routine starts gets its role from a waybill order.
The Routine fires when a pull request opens on the waybill repository from a branch `order/<name>`.
The harness sets `CCR_TRIGGER_REPO` and `CCR_TRIGGER_HEAD_REF` in the environment
and checks out the pull request head,
which puts `waybill/orders/<name>.yml` on disk.
That file names the role, the pass, the model tier, the subject and the tickets.
[orders.md](orders.md) describes it.
The composer reads the file and sets the role.
When the order does not fit its schema,
the composer reports an error that names every violated field.

Without an order, an environment role or a role line, the session has no role:
the composer installs nothing, deletes the hooks file and renders the `# No role` reply.

## What it writes

### The instructions and the task

The composer renders `~/.claude/CLAUDE.md` from the role's profile.
The package ships the profiles under `src/pandoscope/reinset/profiles/`.
A file of the same name under `meta/reinset/profiles/` in the session root replaces the shipped one whole.

For a reviewer and an implementer, the composer appends the task of the order's pass to `CLAUDE.md`.

A reviewer's task is the whole of `skills/original/thread-ledger/review/<pass>.md`,
rendered as a Jinja template from the order and the pull request's clone.
An undefined variable is a composer error.
Before rendering, the composer switches that clone to the review branch
`claude/review-<pass>-<model_tier>-<code><n>` at the pull request head.
The composer supplies two variables itself:

- `findings_contract` is the file `findings.schema.json` beside the pass file.
- `candidates`, for a pass file that uses it,
  holds the hits of the prose check on the lines the pull request adds, or `none`.
  The prose check is `skills/original/writing-prose/check.sh`.
  The composer runs it, and the reviewer never does.

An implementer's task is the pass file `src/pandoscope/reinset/tasks/implementer/<pass>.md.j2`,
rendered as a Jinja template from the order and the subject's clone.
A pass reads only its own file:

| Pass | Works on | With |
| --- | --- | --- |
| `build` | an issue, for a first build | the tickets, and the branch `claude/<code><n>-implement-<step>` from the order's base |
| `fix` | a pull request, for a fix round | the pull request's branch, and the open entries that it owns in the disposition files under `waybill/dispositions/` |

The composer reads the subject from the clone of its repository:
a ref `refs/pull/<n>/head` makes it a pull request.
A build on a pull request is a composer error, and so is a fix round on an issue.
The table `WORKS_ON_A_PULL_REQUEST` in `src/pandoscope/reinset/implement.py` says which subject a pass takes,
so a new pass needs its pass file and its line in that table.
The implementer profile carries the rules that hold for every pass,
and a rule of one pass stands in that pass's file alone.

### The role's skills

The composer copies each skill that the profile names into `~/.claude/skills`.
It looks for a skill in this order:

1. `meta/reinset/skills/<name>`;
2. the skills clone's `original/` and `derived/`;
3. a clone's vendored `.agents/skills/<name>`.

Each copy carries a marker file.
Each run replaces a marked copy whole
and removes the marked skills that the role does not name.
The composer refuses a directory without the marker and leaves it untouched,
and the session then has no role.
[Recovering a session without a role](#recovering-a-session-without-a-role) shows the way out.

### Recovering a session without a role

A skill directory or a `~/.claude/CLAUDE.md` that the composer did not write
makes the composer refuse the role.
Two ways lead back without a new session:

- **Restore from a backup.**
  `pandoscope restore-skill <backup>` copies a backup of a composed skill directory
  to `~/.claude/skills/<name>`.
  The backup must carry the composer's marker,
  and the marker's source names the skill.
  That source must be one the composer searches for the skill in this session,
  and the backup must match it file for file, the marker aside,
  so the command installs nothing that the session's sources do not hold.
  A backup that differs from its source needs the principal's safety switch.
  `--session-root` names the session's clones, as for `pandoscope compose`.
  The command composes nothing, so the session still has no role:
  the principal sends the role line again, or the next SessionStart composes the role.
- **The principal's safety switch.**
  `pandoscope compose --force`, alone or with `--declare <role>`,
  takes over every skill directory of the role and a `CLAUDE.md`
  that the composer did not write, and composes the role over them.
  It lifts no refusal of a role line.

Neither deletes what it replaces:
each moves it below `~/.claude/reinset/taken-over/<stamp>/`,
where the harness reads no skill.
The answers file lists the switch's moves under `taken_over`,
and the role's render names them.

pandoscope/meta's hooks decide who may run which:
the no-role gate opens the restore command,
and only the principal's prompt throws the switch.

### The role's hooks

The composer renders the profile's hooks to `$REINSET_HOOKS`
(default `~/.claude/reinset/hooks.json`).
The environment registers one dispatcher per event,
and the dispatcher reads this file at every fire.

### The answers file

The composer records what it found and what it did in the answers file at `$REINSET_ANSWERS`
(default `~/.claude/reinset/<session_id>.yml`):

| Key | Holds |
| --- | --- |
| `detected` | the harness facts |
| `resolved` | harness, environment, role, [principal](glossary/principal.md) and model (the role is null without an order) |
| `order` | path, role, pass, model tier, subject and tickets (null without an order) |
| `errors` | the composer's errors |
| `installed` | the skills that the role's bundle copied |
| `hooks` | the hooks rendered to `$REINSET_HOOKS` |
| `taken_over` | each move of the safety switch, as a target and the path it was set aside at |

## Memory stores

A profile lists the memory stores of its role as `stores: {required: [...], optional: [...]}`.
A store is present when its variable, such as `SESSION_MEMORY_URL`, is set
and the session root holds a clone under the name of the repository that the variable names.
The composer refuses a role whose required store is not present, and names the store.
The session then has no role.
A missing optional store refuses nothing:
each consumer of that store says once that it is off.
