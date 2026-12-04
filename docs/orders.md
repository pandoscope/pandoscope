# Waybill orders

An order is a file in the waybill repository, `orders/<name>.yml`.
It names the role, the pass, the model tier, the subject and the tickets of one session.
[`pandoscope compose`](compose.md) reads it when that session starts.
Two commands check orders and the shortcode map on their own:
[`order check`](#pandoscope-order-check-file) and [`shortcodes check`](#pandoscope-shortcodes-check-file).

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

| Role | Pattern | Example |
| --- | --- | --- |
| reviewer | `review_<pass>_<model_tier>_<code><n>_<step>` | `review_spec-fidelity_opus_app58_1` |
| implementer | `implement_<pass>_<model_tier>_<code><n>_<step>` | `implement_build_opus_app57_1` |

- An underscore separates the parts, and a hyphen stands only inside a part.
- The subject's part, as `app58`, is its repository's shortcode as written, then its number.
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
    "app": "my-org/my-app"
  }
}
```

The schema `src/pandoscope/reinset/schemas/shortcodes.json` states its shape:
how a shortcode and a repository are written,
where the map stands, and which keys are comments.
The loader in `src/pandoscope/reinset/order.py` adds the two rules that a schema cannot state:
two shortcodes for one repository are an error, and so is a key written twice.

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
