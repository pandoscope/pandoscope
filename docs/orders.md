# Waybill orders

An order is a file in the waybill repository, `orders/<name>.yml`.
It names the role, the pass, the model tier, the subject and the tickets of one session.
[`pandoscope compose`](compose.md) reads it when that session starts.
Two commands check orders and the shortcode map on their own:
[`order check`](#pandoscope-order-check-file) and [`shortcodes check`](#pandoscope-shortcodes-check-file).
A third, [`result check`](#pandoscope-result-check-file), checks the [result file](#the-result-file) of an order.
Placing an order is [`order place`](#pandoscope-order-place).

## The order file

An order must fit a strict schema, `src/pandoscope/reinset/schemas/order.json`.
The schema rejects unknown keys.

| Field | Rule |
| --- | --- |
| `id` | equals the file name |
| `role` | `reviewer` or `implementer` |
| `pass` | required, in lowercase |
| `model_tier` | required, in lowercase letters and digits only |
| `subject` | the issue or the pull request under work, as `owner/repo#n` |
| `tickets` | a list of the same form |
| `checkouts` | a map from `owner/repo` to a ref |
| `answers` | on a fix order only: the id of the review order it answers, a review of the same subject |

The pass names its role's pass file, and the composer fails a pass without one.

## A fix order's work list

A fix order works through a list of findings.
The list has two sources, and a fix order needs work from at least one of them.
A fix order that names a review needs that review's findings,
whatever the disposition files hold.

The first source is the review that the order names in `answers`.
That review's result holds its findings,
as `results/<review id>.json` on the review's branch `order/<review id>`:

```yaml
id: implement_fix_opus_pando162_3
role: implementer
pass: fix
model_tier: opus
subject: pandoscope/pandoscope#162
tickets: [pandoscope/pandoscope#160]
answers: review_spec-fidelity_opus_pando162_2
```

The second source is the waybill's disposition files, `dispositions/<name>.yml`.
Each entry with `status: open` whose `owner` lists the order's subject is work for the order.
A fix order without `answers` reads this source alone:

```yaml
entries:
  - finding: 0
    at: src/pandoscope/cli.py:12
    owner: [pandoscope/pandoscope#162]
    status: open
```

The composer renders both sources into the fix task:
each finding with its index, file, line and text,
and each open entry with its file, finding, place and note.

The composer reads both sources from origin's order branch in the waybill clone,
`refs/remotes/origin/order/<name>`, whatever that clone has checked out:
a fix of a waybill pull request switches the clone to that pull request's branch.
A review's result that the order's branch lacks comes from the review's branch.
An entry whose status the worker sets on `main` stays in the task of a later run.

An orchestrator and a probe have no order:
the [principal](glossary/principal.md) starts an orchestrator, and a probe is started from within a session.

## The order's name

An order that fits the schema must also fit its role's name pattern.
The table `PATTERNS` in `src/pandoscope/reinset/order_name.py` states the patterns:

| Role | Example |
| --- | --- |
| reviewer | `review_spec-fidelity_opus_pando58_1` |
| implementer | `implement_build_opus_pando57_1` |

- An underscore separates the parts, and a hyphen stands only inside a part.
- The subject's part, as `pando58`, is its repository's shortcode as written, then its number.
- The last part is the step. It counts from 1.
  A repeat run of a step takes a letter from `b`.
- A name that disagrees with a field fails, and the error names the part.
- A name that begins with `review` or `implement` needs the role of that pattern.

## Shortcodes

The shortcodes have one source, the waybill's `shortcodes.json`.
The [composer](compose.md#where-the-role-comes-from) reads it on the order's branch.
It maps each shortcode to its repository, in the format the thread ledger reads:

```json
{
  "repos": {
    "pando": "pandoscope/pandoscope"
  }
}
```

The schema `src/pandoscope/reinset/schemas/shortcodes.json` states its shape:
how a shortcode and a repository are written,
where the map stands, and which keys are comments.
The loader in `src/pandoscope/reinset/order.py` adds the two rules that a schema cannot state:
two shortcodes for one repository are an error, and so is a key written twice.

## The result file

A session that an order fired leaves its result in the waybill as `results/<name>.json`,
beside `orders/<name>.yml` on the order's branch.
The file is JSON, and the schema `src/pandoscope/reinset/schemas/result.json` states its fields;
the schema's `description` of each field says what the field holds.
One schema covers the result of every role an order names.
The schema allows a top-level field it does not name, so the result can grow,
but a result that holds `session_url` fails: a link to the session repeats the session's id.

The driver writes the file when the session starts:

```json
{
  "order_id": "implement_build_opus_pando120_2",
  "role": "implementer",
  "session_id": "session_01Rat4teS4Q263fYtWVL1Pix",
  "checkouts": [
    {"repository": "pandoscope/pandoscope", "commit": "ece2d72a3c4a2b3f0f56d71b1b1d1ea6c8a6bd10"},
    {"repository": "pandoscope/waybill", "commit": "0ffe517e73008929cea4d1588530295dc446e6fa"}
  ],
  "state": "incomplete"
}
```

## `pandoscope result check FILE...`

Validate result files against the result schema.
The command prints every violation with its field,
and a file it cannot read or parse as JSON fails.
It exits 1 when any file fails.

## `pandoscope result end`

End the result of the implementer order that fired the session, and push it on the order's branch.
The session's end runs it.
The order comes from the trigger, as for [`pandoscope compose`](compose.md),
and the session's clones from `--session-root`, else `$SESSION_ROOT`, else the working directory.
A session without an order, or with an order of another role, ends nothing:
the review driver ends a reviewer's result.

The implementer writes its part of the result into the file in its waybill clone.
The profile and the pass files say which keys.
The end reads that file and the work, and writes the rest:

- A build is done when the branch its task names is on origin,
  holds a commit over the base,
  and a pull request has the branch's head as its own.
- A fix is done when every finding of the review it answers has one disposition,
  each commit of an addressed finding is on the pull request, between its base and its head,
  and each disposition entry the order was given has left `open` on the waybill's default branch.
  The entries given are those open on the order's branch.

A run that is done ends `complete`; any other run ends `failed`, and the result names each check that did not hold.
Work the end cannot read fails the run too, and the error names what it could not read:
no clone of the subject's repository, a fetch that git cannot do, or a work list that cannot be read.
The end is one commit over the tip of the order's branch, and it changes the result file alone.
A later end replaces an earlier one, and an end that the branch already holds commits nothing.

The command prints the state and the commit, then each check that did not hold.
It exits 0 on a complete end, 2 on a failed end, which it pushes all the same,
and 1, with nothing pushed, when it cannot read the order, the start record or the session, or the push fails.

## `pandoscope order check FILE...`

Validate order files against the schema that the composer uses, and against the name patterns.
The shortcodes come from `shortcodes.json` beside the `orders/` folder,
and a missing shortcodes file fails every order.
So does a second shortcode map anywhere in the waybill,
such as another `shortcodes.json` or a `repo-codes.json`.

A fix order fails when its [work list](#a-fix-orders-work-list) is empty.
It also fails when it names a review whose result holds no finding or does not exist,
even when a disposition entry gives it work.
The message says what each source held,
and asks for a review with findings in `answers`, or a disposition entry first.
The check finds each source from the waybill checkout that holds the order:

- The disposition files stand in its `dispositions/` folder.
  A checkout without that folder cannot check a fix order.
- The review's result stands in its own tree when the order's branch stacks on the review's branch.
  Otherwise the check asks `origin` for the branch `order/<review id>` and fetches it.
  A checkout that has not fetched the branch, as a pull request check's has not, reads the result all the same.
  A missing branch, or a branch without the result, means the result does not exist.
  A checkout that is no git clone, or a fetch that fails, cannot check the order.

The check reads nothing of the waybill for any other order.

The command prints every violation with its field.
It exits 1 when any file fails.
Waybill's pull request checks run it.

## `pandoscope order place`

Place an order in the waybill: the command computes the order's name, checks the order, and opens its pull request.

```bash
pandoscope order place --waybill ../waybill \
  --role implementer --pass build --model-tier opus \
  --subject pandoscope/pandoscope#27 --tickets pandoscope/pandoscope#27
```

- **The flags are the fields.**
  Each field of the order schema but `id` is a flag, with `_` written as `-`.
  A list field, as `--tickets`, takes one or more values,
  and a map field, as `--checkouts`, takes `owner/repo=ref` entries the same way.
  A flag the schema does not know is refused.
  `--waybill` names the clone of the waybill repository.
- **The placer gives the step, and the command adds the repeat letter.**
  `--step` takes the order's position in its chain, a whole number from 1, and defaults to 1.
  Orders that run side by side share a number.
  The command never derives the number from existing branches.
  When the remote holds an order branch of the same role, pass, tier, subject and step,
  the command appends the next letter:
  `2` exists, so the new order is `2b`; `2` and `2b` exist, so it is `2c`.
  The letter follows the highest letter taken at the step, and `--step` takes no letter.
- **The name is computed.**
  The command builds the name by the rule that `order check` reads.
- **The check comes first.**
  The command writes the order file in a scratch folder and runs `order check` on it.
  The check reads the clone given by `--waybill` as the checkout that holds the order:
  its shortcodes, and for a fix order its `dispositions/` folder and the review's result.
  A clone behind the remote's default branch can miss a disposition entry.
  When the check fails, the command prints the check's message, exits 1 and writes nothing to the waybill.
- **Then the order is placed.**
  The command creates the branch `order/<name>` from the remote's default branch,
  commits `orders/<name>.yml`, pushes, and opens the pull request `order: <name>` with `gh api`.
  The commit and the pull request name the subject and the tickets.
  When `LEDGER_SESSION_URL` is set, they also name the placing session.

With `--dry-run`, the command prints the name and the order file and stops after the check.

The command refuses, exits 1 and says what to do,
when the clone has uncommitted changes,
when every repeat letter of the step is taken,
and when the clone holds a branch of the computed name already.
A dry run skips the first refusal.

## `pandoscope shortcodes check FILE`

Check a shortcode map alone, without an order:
the waybill's `shortcodes.json`, or a candidate under another name that is to replace it.
The command runs the schema,
and the loader's check for two shortcodes of one repository and for a key written twice.
It then runs the guard against a second map in the file's folder, with `FILE` as the one source.

The command prints each failure with the file name and exits 1.
