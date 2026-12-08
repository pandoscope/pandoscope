# Org commands

These pages describe the commands that manage an [org](../../glossary/org.md), one page per command.
[The guide](../README.md) explains the model that the terms here come from,
and [output.md](../output.md) describes what `status` and `apply` print and how they exit.
`pandoscope <command> --help` prints each command's flags.

## For the whole org

- [`pandoscope init org ORG --meta DIR`](init-org.md) writes the first config of an **org** that exists into a new directory, and changes nothing on the forge.
- [`pandoscope status org --meta DIR`](status-org.md) shows how a whole **org** stands against its config, and changes nothing.
- [`pandoscope apply org --meta DIR`](apply-org.md) brings a whole **org** to its config on the forge: the release bot, the board, the variables and secrets, then every repository, which it creates, [stamps](../../glossary/template-stamp.md) and reconciles.
- [`pandoscope org init ORG`](org-init.md) creates the **org**'s repositories, [stamps](../../glossary/template-stamp.md) them and reconciles their settings.
- [`pandoscope org sync ORG`](org-sync.md) brings an **org** that `org init` set up back to its `org.yml`.
- [`pandoscope org release-bot ORG`](org-release-bot.md) creates the **org**'s release-bot GitHub App and keeps its key.

## For one member repository

- [`pandoscope init repo --meta META`](init-repo.md) writes the entry of a new member repository into the config.
- [`pandoscope status repo NAME --meta META`](status-repo.md) shows how a member repository stands against the config, and changes nothing.
- [`pandoscope apply repo NAME --meta META`](apply-repo.md) writes a member repository's config to the forge.

## For a config pull request

- [`pandoscope status snapshot --meta META`](status-snapshot.md) checks that a config pull request carries the snapshot of each entry it adds or changes, and reads git only.
