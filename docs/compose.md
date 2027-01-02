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
The harness sets `CCR_TRIGGER_REPO` and `CCR_TRIGGER_HEAD_REF` in the environment.
The composer reads `orders/<name>.yml` and `shortcodes.json`
from origin's order branch in the waybill clone,
`refs/remotes/origin/order/<name>`, whatever the clone's tree holds:
a review of a waybill pull request switches that clone to the reviewed head.
A clone that tracks no ref of the branch fetches it first.
The order file names the role, the pass, the model tier, the subject and the tickets.
[orders.md](orders.md) describes it.
The composer reads the file and sets the role.
When the order file is no YAML,
or holds a value that the YAML loader cannot build,
the composer reports an error that names the file and holds the loader's message.
When `shortcodes.json` is not UTF-8,
the composer reports an error that names the file.
When the order does not fit its schema,
the composer reports an error that names every violated field.

Without an order, an environment role or a role line, the session has no role:
the composer installs nothing, deletes the hooks file and renders the `# No role` reply.

## What it writes

### The instructions and the task

The composer renders `~/.claude/CLAUDE.md` from the role's profile.
The package ships the profiles under `src/pandoscope/reinset/profiles/`.
A file of the same name under `meta/reinset/profiles/` in the session root replaces the shipped one whole.
A profile that is no YAML is a composer error that names the file.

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
| `fix` | a pull request, for a fix round | the pull request's branch, and its [work list](orders.md#a-fix-orders-work-list): the findings of the review it answers, and the open entries that it owns in the waybill's disposition files |

The composer reads the subject from the clone of its repository:
a ref `refs/pull/<n>/head` makes it a pull request.
A build on a pull request is a composer error, and so is a fix round on an issue.
The table `WORKS_ON_A_PULL_REQUEST` in `src/pandoscope/reinset/implement.py` says which subject a pass takes,
so a new pass needs its pass file and its line in that table.
The implementer profile carries the rules that hold for every pass,
and a rule of one pass stands in that pass's file alone.
Either pass file also gets the order's result file in the waybill clone, `waybill/results/<order id>.json`.
The implementer writes its part of the result there,
and [`pandoscope result end`](orders.md#pandoscope-result-end) ends it.

### The role's skills

The composer copies each skill that the profile names into `~/.claude/skills`.
It looks for a skill in this order:

1. `meta/reinset/skills/<name>`;
2. the skills clone's `original/` and `derived/`;
3. a clone's vendored `.agents/skills/<name>`.

Each copy carries a marker file.
Each run replaces a marked copy whole
and removes the marked skills that the role does not name.
The composer refuses a directory without the marker and leaves it untouched.

### A skill's paragraph

A skill can bring one paragraph to the role file of every role that loads it,
so that the paragraph has one home, the skill.
The skill keeps it in `role-paragraph.md` in its folder:
the body is the paragraph,
and the front matter may list `except_roles`, the roles that do not get it.
The front matter may also name the paragraph with a `title`,
which markdownlint takes for the file's first heading;
the role file does not carry it.

```markdown
---
title: The turn's end
except_roles: [reviewer]
---
The paragraph, its lines broken at clauses.
```

A profile marks the paragraph's place with a slot, a line of its own:
`{paragraph: <skill>}`.
The paragraph takes the slot's line at the slot's indent,
so a slot inside a list item keeps the paragraph in that item.
A paragraph without a slot follows the profile's prose.
Above the paragraph the composer writes a comment that names the skill and the file it read,
`<!-- from the <skill> skill: <path> -->`.

The composer reads the file from the source it installs the skill from.
These are composer errors:
a profile whose prose repeats the words of a paragraph that one of its skills brings,
a slot that no paragraph fills,
two slots for one skill,
and a paragraph file off this format.
The error for a slot that no paragraph fills names the skill folder the composer read;
the cause, a folder without `role-paragraph.md` or front matter that excepts the role;
the commit checked out in the folder's clone,
or the clone and what git said when it names no commit there,
or what git said when the folder is in no clone;
without git on PATH, it says the commit is unknown and why;
and the next step: bring that clone up to date, then declare the role again.
A skills clone behind this repository's clone is the usual cause.
When the profile does not list the slot's skill, there is no folder to read:
the error says the profile does not list the skill,
and gives the next step: add the skill to the profile's skills, or remove the slot.

### The role's hooks

The composer renders the profile's hooks to `$REINSET_HOOKS`
(default `~/.claude/reinset/hooks.json`).
The environment registers one dispatcher per event,
and the dispatcher reads this file at every fire.

### The role's subagent types

A profile lists the agent types that its role may start as `subagents: [...]`,
an empty list when the role starts none.
Only the orchestrator lists a type:
`scratch-builder`, for code that is never merged,
such as a probe, an experiment, an example or a one-off script.
The package ships each type as `src/pandoscope/reinset/subagents/<type>.yml`,
with its description and its prompt.

The composer writes each listed type to `~/.claude/agents/<type>.md`,
where the harness reads custom agent types.
Every type gets the same tools, `SUBAGENT_TOOLS` in `src/pandoscope/reinset/subagents.py`:
file reading and writing, search and the shell.
An agent of such a type has no connector tool, no session tool and no Agent tool.
Each written file carries a marker comment in its frontmatter.
Each run replaces a marked file and removes the marked files that the role does not list.
The composer refuses a file of a listed type without the marker and leaves it untouched.

The composer renders the list into the gate data:
the gate in the hooks file carries it under `subagents`.
The environment's tool gate reads it there.
What the tool gate does with an unlisted type is the environment's choice.
By default the tool gate records a call of a type that it does not expect,
and lets the call run.
A profile without the list, or with a type that has no file, is a composer error.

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
| `subagents` | the agent types that the composer wrote |
| `hooks` | the hooks rendered to `$REINSET_HOOKS` |

## Memory stores

A profile lists the memory stores of its role as `stores: {required: [...], optional: [...]}`.
A store is present when its variable, such as `SESSION_MEMORY_URL`, is set
and the session root holds a clone under the name of the repository that the variable names.
The composer refuses a role whose required store is not present, and names the store.
The session then has no role.
A missing optional store refuses nothing:
each consumer of that store says once that it is off.
