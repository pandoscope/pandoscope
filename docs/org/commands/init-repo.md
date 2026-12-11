# `pandoscope init repo --meta META`

```text
pandoscope init repo --meta META [--name NAME] [--kind KIND] [--store STORE]
    [--purpose PURPOSE] [--private | --public] [--agent LOGIN]
    [--approver LOGIN...] [--template-ref REF]
```

A wizard for a new member repository of an [org](../../glossary/org.md) whose config runs.
It writes the repository's entry into `org.yml` at the root of the config checkout, `--meta`.
What the reconcilers set comes from `org.yml`, or from a config's own confs under `scripts/`
([The reconcilers](../README.md#the-reconcilers)); `init repo` changes neither.
It changes nothing on the forge.

```sh
pandoscope init repo --meta ~/src/meta --name my-repo --kind code \
  --purpose "My repo." --private
```

## What `init repo` does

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
once its checks are green.
