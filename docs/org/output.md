# What `status` and `apply` print

`pandoscope status repo` and `pandoscope apply repo` print the same report,
with the same grades, record states and exit codes.
[The command pages](commands/README.md) say what each of them prints when,
and [the guide](README.md) explains the model behind it.

## Records

The report holds one record per line.
A record names what it is about, its state, and who can act on it.

| State | Means | Who can act |
| --- | --- | --- |
| `OK` | the forge equals the config | nobody |
| `DONE` | this run made the change | the tool |
| `NOTE` | a fact, or a difference where `apply` does not write | nobody |
| `INFO` | a fact about the run | nobody |
| `UNREAD` | a section of the forge the caller may not read | nobody |
| `CHANGE` | a change that `apply` would make | the owner |
| `DELETE` | a deletion that `apply` would make | the owner |
| `DRIFT` | the forge differs from the snapshot where `apply` writes | the owner |
| `MISSING` | something that the config needs is missing | the owner |
| `MANUAL` | a step that only a person can take | the owner |
| `FAILED` | a step that failed | the owner |
| `SKIPPED` | a step that did not run | the owner |
| `APPROVAL` | the plan waits on the owner's approval | the owner |

A record names a file of the secrets directory relative to the config checkout, such as `.secrets/LABELS_TOKEN`.
A planned reconcile of a repository not created yet counts the most it would set:
a new repository holds some settings already.

A change that waits on the owner's approval is the owner's.
A limit of the forge's plan that nobody can change is a `NOTE`,
such as rulesets or `allow_auto_merge` on a private repository under GitHub Free.
[The guide](README.md#drift) says where `apply` writes,
and so where a difference is `DRIFT` and where it is a `NOTE`.

`apply` prints each phase under a heading line of its own, such as `plan:` or `result:`.
A refusal's reason stands first, under `refused:`, and the plan it refuses follows.
A **stamp** is one line of the report: what copier and the template's tasks print is not shown,
unless the **stamp** fails, and then its last lines go with the failure.

## Grades

The grade says how the report knows the forge.
The first line of `status` names it.

- `verified`: it read the forge in this run.
- `not verified`: it read only part of the forge.
  It names what it could not read:
  a section the caller may not read, or a reconciler whose read was refused.
  Each is an `UNREAD` line that nobody has to act on.
  The reconcilers print their own refused reads as `UNREAD`.
- `as of the snapshot`: it could not read the forge.
  It names the snapshot's commit and when the snapshot was taken.
- `unknown`: there is no snapshot,
  or the config or the snapshot changed since the last `apply`.

## Exit codes

| Code | Means |
| --- | --- |
| 0 | verified equal; notes are allowed |
| 1 | a difference, or someone has to act: a `CHANGE`, `DELETE`, `MISSING`, `MANUAL` or `DRIFT` record, a skipped or failed step, or approval needed |
| 2 | refused input |
| 3 | nothing known to differ, but not verified against the forge, or only part of it read |

An `UNREAD` line alone exits 3.

A call to the forge can fail where no record can say so.
The command then prints `error:` with the cause, after every line it printed before, and exits 3.
`init repo` exits the same way.
In `status`, a failed read of the forge grades the report from the snapshot instead.

## `--json`

Both commands take `--json`.
It prints one JSON record per line, with these fields:

- `what`: the object the record is about;
- `state`: the record's state;
- `text`: the line's words;
- `desired`: what the config desires, where it is known;
- `observed`: what was observed, where it is known;
- `grade`: how `observed` is known;
- `who`: who can act, `tool`, `owner` or `nobody`.

The approval prompt goes to stderr, so stdout holds only the records.
