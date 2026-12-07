# `pandoscope org release-bot ORG`

```text
pandoscope org release-bot ORG --meta META [--name NAME] [--secrets DIR] [--drag]
```

Creates the [org](../../glossary/org.md)'s release-bot GitHub App through GitHub's app-manifest flow,
and keeps its private key.
Every **stamped** workflow mints its token from this app.

```sh
pandoscope org release-bot my-org --meta ~/src/meta --name my-app-release-bot
```

## What `org release-bot` does, in order

1. It opens the secrets directory and locks it until the key is kept.
   The directory is `--secrets`, by default `<meta>/.secrets/orgs/<org>`.
   Missing directories are created with mode 0700,
   and the secrets directory ends up with mode 0700.
2. It makes sure that GitHub's API answers over verified TLS.
3. It makes sure that no public GitHub App has the name.
4. It prints what to check on GitHub.
   It then opens a page in the browser, from a file only you can read,
   that sends the app's manifest to GitHub:
   owned by the **org** and installable only there,
   no webhook, no events,
   and the permissions that the **stamped** workflows need:
   merges, releases, template updates and the **org**'s project board.
5. GitHub's page must create the app it names for the **org**.
   After "Create GitHub App" the browser lands on `https://github.com/organizations/<org>/settings/apps`,
   with a one-time code and the flow's random `state` in the address.
   Paste that address into the terminal; it is not shown.
   The command takes the code only from that page,
   with this flow's state and one plain code,
   and asks again, up to three times, for anything else.
6. It exchanges the code for the app's credentials at once,
   in one HTTPS request of its own to api.github.com.
   It keeps them only if the app belongs to the **org**,
   carries the requested name and the slug that name gives,
   holds exactly the release bot's permissions,
   and subscribes to no events.
7. It first writes the **org**, slug, app id and client ID to `release-bot.json` in the secrets directory.
   It then writes the private key to `RELEASE_BOT_PRIVATE_KEY.pem` next to it.
   Both go through temp files with mode 0600, in the directory as it was opened and checked.
   It flushes the key to the drive before it links the key into place.
   On a filesystem without hard links the key is created in place, never over an existing file.
   Temp files that an interrupted run left behind are removed.
8. It prints the slug, the app id, the client ID and the key's path,
   and opens the app's install page last: choose all repositories there.

The client secret is not kept, nothing secret is printed,
and a failed exchange never shows the code.

The credentials step of [`org init`](org-init.md) reads the key from the secrets directory.
`org init` takes the app's slug from `--release-bot-app` and its client ID from `--release-bot-client-id`.
The command prints both.

## The name

The name defaults to `<org>-release-bot`, shortened to fit.
It takes up to 34 letters, digits and single inner hyphens,
so its lowercase is the slug that GitHub gives it.
App names are unique across GitHub.
A public app of that name stops the command before the browser opens.
A private one only shows on GitHub's form:
stop there and run again with another `--name`,
because an app renamed on that form is refused.

## `--drag`

A browser with several profiles opens links in the profile used last,
which may not be the one logged in as an **org** owner.
With `--drag` the command opens no browser.
It shows the manifest page in Finder, to drag into the right window,
and prints the install link to copy into the same window.

## What `org release-bot` refuses

Before GitHub creates anything, it refuses:

- an **org** that is not a GitHub org name;
- a name of another shape;
- a secrets directory that is not yours, not a real directory, or writable by anybody else;
- a path to it with a directory above that is neither yours nor root's,
  or that others can write and is not sticky;
- a path through a symlink that is not root's in a directory only root can change;
- a path with `..`;
- a secrets directory that already holds a key: move the key away to replace the app;
- a secrets directory that another run holds, after waiting a few seconds for its lock;
- a GitHub API that does not answer over verified TLS;
- a name that a public app has.

The empty placeholder that the credentials seed lays out is not a key, and gets filled.

After GitHub created the app, it refuses an app that is not the one asked for,
and a slug or client ID without GitHub's shapes, before anything is written.
An app it refuses is to be deleted, never kept.

## When a run stops

If the browser lands anywhere other than the **org**'s apps page, do not paste:
delete the new app on the **org**'s apps page.
If the flow stops before the key is kept, the command names the **org**'s apps page.
Delete the app there before running again,
because a key fetched with its code stays valid until the app is gone.

## How `org release-bot` exits

It exits 0 once the key is kept and the install page is opened.
Most refusals print `error:` and exit 2:
those of the **org**, the name, the secrets directory's checks and lock, the pasted address and the app.
A key already in the secrets directory, an unreachable API or a failed exchange stops the command with exit 1.

## What `org release-bot` needs on the host

The command needs no `gh`:
the exchange takes no token,
and the browser is where you are logged in as an **org** owner.
`--drag` shows the page in Finder on macOS;
elsewhere it prints the page's path to drag.
