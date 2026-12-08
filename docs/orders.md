# Waybill orders

An order is a file in the waybill repository, `orders/<name>.yml`.
It names the role, the pass, the model tier, the subject and the tickets of one session.
[`pandoscope compose`](compose.md) reads it when that session starts.
Two commands check orders and the shortcode map on their own:
[`order check`](#pandoscope-order-check-file) and [`shortcodes check`](#pandoscope-shortcodes-check-file).
A third, [`result check`](#pandoscope-result-check-file), checks the [result file](#the-result-file) of an order.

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

The pass names its role's pass file, and the composer fails a pass without one.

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
The file is JSON.
It must fit one schema, whatever role the order names: `src/pandoscope/reinset/schemas/result.json`.
The schema allows a top-level field it does not name, so the result can grow.
It takes the order's id, its role and the form of a ticket from the order schema.

Every result holds the fields that the driver writes at session start:

| Field | Rule |
| --- | --- |
| `order_id` | the order's `id` |
| `role` | the order's `role` |
| `session_id` | the session's id, as `session_…` |
| `checkouts` | a list: per checkout, its `repository` as `owner/repo` and the `commit` it stands on |
| `state` | `incomplete`, `complete`, `failed` or `blocked` |

A result holds no link to its session, because the link repeats `session_id`.
The schema allows other top-level fields it does not name, but a result that holds `session_url` fails.

A result whose `state` is not `incomplete` adds two fields:

| Field | Rule |
| --- | --- |
| `tickets_read` | the tickets the session read, as `owner/repo#n` |
| `discoveries` | work outside the task: a ticket as `owner/repo#n`, or text; an empty list when there is none |

A complete reviewer result adds the fields that the review driver's schema requires,
in that schema's form: `pr`, `head`, `pass`, `model_tier` and `findings`.
Each finding has the review driver's fields:
`file`, `line`, `rule`, `input`, `finding_basis`, `confidence` and `finding`, and no other.

A complete implementer result whose `pass` is `fix` adds `dispositions`,
one entry for each finding the session was given:

| Field | Rule |
| --- | --- |
| `finding` | the finding's position in the findings, counted from 0 |
| `disposition` | `addressed` or `declined` |
| `commit` | the commit that fixes the finding; required when `addressed` |
| `reason` | why the finding is declined; required when `declined` |

## `pandoscope result check FILE...`

Validate result files against the result schema.
The command prints every violation with its field,
and a file it cannot read or parse as JSON fails.
It exits 1 when any file fails.

## `pandoscope order check FILE...`

Validate order files against the schema that the composer uses, and against the name patterns.
The shortcodes come from `shortcodes.json` beside the `orders/` folder,
and a missing shortcodes file fails every order.
So does a second shortcode map anywhere in the waybill,
such as another `shortcodes.json` or a `repo-codes.json`.

The command prints every violation with its field.
It exits 1 when any file fails.
Waybill's pull request checks run it.

## `pandoscope shortcodes check FILE`

Check a shortcode map alone, without an order:
the waybill's `shortcodes.json`, or a candidate under another name that is to replace it.
The command runs the schema,
and the loader's check for two shortcodes of one repository and for a key written twice.
It then runs the guard against a second map in the file's folder, with `FILE` as the one source.

The command prints each failure with the file name and exits 1.
