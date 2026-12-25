# `pandoscope apply repo NAME --meta META`

```text
pandoscope apply repo NAME --meta META [--json] [--force] [--workdir DIR]
```

One of the two commands that write to the forge, with [`apply org`](apply-org.md).
The owner runs it at a terminal, from the branch of the config pull request, before the merge.
A terminal is a standard input that is one; the output may go through a pipe such as `tee`.
`apply org` runs the same steps for every repository of an [org](../../glossary/org.md).

## What `apply` does, in order

1. It refuses a config checkout with uncommitted changes,
   and names the snapshot when that is the only one.
   It refuses a branch that lacks the newest commit of the default branch.
2. It prints the config commit that it applies, the branch and its pull request.
3. It compares the forge with the committed snapshot `snapshot/<name>.yml`.
   It refuses, before any write, when the two differ in what it would write.
   The refusal updates the snapshot and prints the drift, ready to review and commit.
4. A section of the forge that the caller may not read is an `UNREAD` line, as in `status`.
   It refuses, before any write and with exit 3, when that section is one it writes.
5. It shows the plan, one line per change, each deletion a `DELETE` line of its own.
6. It refuses, before any write, a plan with a **stamp**
   when the token that `gh` uses lacks the `workflow` scope that the push needs.
7. It refuses, before the approval, a plan with a **stamp** when [the agent's signing setup](../README.md#the-agent-that-signs-the-stamp) fails:
   - `.secrets/agent.gitconfig` is missing;
   - the file signs with anything but SSH;
   - it names a key that is not one of the agent's signing keys on the forge;
   - it names a key that cannot make a trial signature, because its private key is not in ssh-agent;
   - `GIT_AUTHOR_*` or `GIT_COMMITTER_*` in the environment would name someone else.

   Each refusal names what to set up.
   The command shows the refusal, then the plan it refuses, and exits 1, with or without a terminal.
8. It writes nothing until the pull request's head is the config checked out,
   every check on that head is green,
   and every check suite of GitHub Actions on that head has completed.
   Each check and each status counts, several of one name too.
   A check that ran again on the head counts by its newest run: a rerun, or a run after an edit of the pull request,
   replaces the one before it. A check is a name of one app, and for GitHub Actions of one workflow on one event,
   so two workflows, two events or two apps that name a check alike are two checks, and each counts.
   A status counts by its newest, as the forge's combined status gives it.
   Three checks turn green only after `apply`, so they are left out:
   - `pandoscope snapshot`, the snapshot gate;
   - `merge approval`, since an approver approves the pull request after `apply`;
   - `ci-ok`, which is red while either of the other two is.

   A check suite of GitHub Actions that is queued or in progress refuses, as a red check does.
   Other apps' suites are not waited for: an installed app that runs no check leaves its suite queued for good.
   A head with no check but these three refuses too, since nothing has tested the config.
   The [principal](../../glossary/principal.md) may override the red checks and the suites with `--force`.
   `--force` names each check and suite it overrode, and never reaches a reconciler.
9. It asks for approval at a terminal.
   Without one it stops after the plan, and says approval is needed.
   This approval is the go for writing to the forge.
   The pull request's approval comes after `apply`, on the head that holds the snapshot,
   and is the go for the merge.
10. It creates the repository.
11. It **stamps** `main`'s first commit at the full commit that the entry's template ref resolves to.
    The **stamp** passes its own hooks first.
    A **stamp** without a hook configuration has no hooks to pass.
    The commit is pushed only when it carries the agent's name and a signature.
    A `main` that has commits is not **stamped**.
    The plan says [what its **stamp** lacks](status-repo.md#the-stamp-of-a-main-with-commits).
12. It reconciles the repository, unless [its **stamp** is missing or another one](status-repo.md#the-stamp-of-a-main-with-commits),
    narrowed to it ([The reconcilers](../README.md#the-reconcilers)):
    with `pandoscope`'s own reconcilers on what `org.yml` declares, or, for a config without `org_settings`,
    with its own scripts and confs, narrowed with `SYNC_REPOS=only:<name>`.
    Either reads secret material from the config's secrets directory.
    It sets a secret that is missing.
    With `pandoscope`'s own reconcilers, it replaces one that exists where its file is newer than the forge's secret,
    as the plan's `CHANGE` line said, and leaves it alone otherwise;
    a config's own scripts leave every secret that exists alone.
13. After the reconcile, it compares the forge with every setting that a reconciler reported fixed.
    A setting that the forge did not take is `DRIFT`, not done.
14. It checks the repository.
15. It writes the snapshot of what it acted on, also when a step failed, with the steps that ran.
    It prints the commands that commit the snapshot onto the same branch, with a prepared message.
    The commit command makes the commit the agent's, signed, as the **stamp** is:
    it names the agent's git config file, its login and its noreply address.
    Where that file is not set up, the line is `MANUAL` and names the setup first.
    Its last line names the pull request for an approver to approve, and then to merge.
    When the read of the forge after the writes fails, the snapshot is a `FAILED` line instead,
    and the run exits 1.

A rerun from the same config pull request's branch resumes where the last run stopped.

## What `apply` refuses

It refuses what [`status` refuses](status-repo.md#what-status-and-apply-refuse),
and each refusal of the steps above.
