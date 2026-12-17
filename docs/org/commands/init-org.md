# `pandoscope init org ORG --meta DIR`

```text
pandoscope init org ORG --meta DIR [--project NAME] [--description TEXT]
    [--approver LOGIN...] [--agent LOGIN] [--forge-plan PLAN]
    [--protection PROTECTION] [--release-bot NAME] [--board-url URL]
    [--agent-signing-key PATH] [--as LOGIN]
```

A wizard for the first config of an [org](../../glossary/org.md) that exists on the forge.
It writes the first `org.yml` into `DIR`, a new local directory,
and lays out the secrets directory there.
It changes nothing on the forge.

```sh
pandoscope init org my-org --meta ~/src/my-org-meta \
  --project my-app --description "My app." \
  --approver my-login --agent my-bot \
  --forge-plan free --protection merge-bot \
  --agent-signing-key ~/.ssh/my-bot-signing.pub
```

## The account it acts as

Its first line names the account it acts as, one of the accounts that `gh` holds,
and the account its commits carry: the agent of the org file.
`--as LOGIN` picks one of `gh`'s accounts.
Without it, `gh`'s only account acts.
When `gh` holds several, they are listed and one is asked for at a terminal;
without a terminal the run is refused, naming `--as`.
The account must be an owner of the **org**, with a token that holds the `repo` and `read:org` scopes.
Each refusal is one `error:` line that names the remedy.

## What `init org` writes

`DIR` must not exist yet, or be empty.
A `DIR` whose path passes through a symlink that someone other than root may change is refused,
and the refusal names the resolved path to pass instead.

`org.yml` holds the default repo plan:
`meta`, the project's code repository, the [memory repos](../../glossary/memory-repo.md) and `waybill`, all private,
each [stamped](../../glossary/template-stamp.md) entry at the default template ref.
The **org** must not hold repositories that the plan lacks.
Above the repositories, the org section `org_settings` holds:

- `plan`, the forge plan that the protection was chosen for: `free`, `team` or `enterprise`;
- `protection`, how `main` is protected:
  `rulesets` (a paid plan, or public repositories),
  `merge-bot` (the merge-bot workflow, which works on the free plan with private repositories:
  nothing on the forge holds `main` there, the collaborator settings keep people at triage,
  so only the bot and the **org**'s owners can write to it),
  or `none`, knowingly;
- `board`, the project board, by title until it exists, then by URL;
- `release_bot`, the release-bot GitHub App, by its wanted name and its `permissions`,
  a map from GitHub App permission name to level, `read` or `write`;
  a name whose label on GitHub's settings page [pandoscope](../../glossary/pandoscope.md) does not know passes with a warning;
  each that `init org` writes with its reason as a comment;
  `apply` creates the app with exactly those permissions, and writes its slug and client ID beside the name;
- `variables`, each with a value and a scope (`all`, `only:<repos>` or `except:<repos>`);
- `secrets`, each by name, scope and purpose, never its value.

The format's authority is `parse_section` in [`src/pandoscope/org/orgsection.py`](../../../src/pandoscope/org/orgsection.py).
`pandoscope`'s reconcilers read this section directly:
`init org` writes no script and no conf ([The reconcilers](../README.md#the-reconcilers)).

The secrets directory is `DIR/.secrets`, private to the account that runs the command,
with one empty file per secret that the org section names.
The command prints each file's full path and purpose:
put each secret's material into its file before `apply`.
The release bot's key is no such file: `apply` writes it when it creates the app.
`DIR/.secrets/agent.gitconfig`, private like the secret files, names the agent's SSH signing key,
the path that `--agent-signing-key` gives, with which the agent signs the **stamps** and the config commits
([The agent that signs the stamp](../README.md#the-agent-that-signs-the-stamp)).
A path that is neither absolute nor under `~` is made absolute.
`DIR/.gitignore` keeps the secrets directory out of git.

## What it asks

It asks only what the flags leave open:
the project's name and purpose, the approvers, the agent, the path of the agent's public SSH signing key,
the forge plan (offering the plan the forge names),
and the protection of `main` (offering `merge-bot` on the free plan, `rulesets` on any other).
It then shows one screen: the org file, each secret file with its purpose,
the signing key that `agent.gitconfig` would name, and the protection chosen.
It asks for one confirmation of that screen, and only then writes.

Without a terminal it asks nothing.
A run that lacks a flag for a question ends with a `not written` line that names each such flag,
and exits 2, as for refused input.
A run with every flag shows the screen and writes nothing.

Its last line is the `status org` command to run next;
[`apply org`](apply-org.md) then writes the config to the forge.
