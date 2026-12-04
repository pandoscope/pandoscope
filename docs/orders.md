# Checking orders and shortcodes

## `pandoscope order check FILE...`

Validate waybill order files against the schema that the composer
uses, and against the name patterns.
The shortcodes come from `shortcodes.json` beside the `orders/` folder,
and a missing shortcodes file fails every order.
So does a second shortcode map anywhere in the waybill,
such as another `shortcodes.json` or a `repo-codes.json`.
The command prints every violation with its field. It exits 1
when any file fails. Waybill's pull request checks run it. A broken
order therefore turns red before anyone fires on it.

## `pandoscope shortcodes check FILE`

Check a shortcode map alone, without an order:
the waybill's `shortcodes.json`, or a candidate under another name that is to replace it.
The command runs the schema,
and the loader's check for two shortcodes of one repository and for a key written twice.
It then runs the guard against a second map in the file's folder, with `FILE` as the one source.
It prints each failure with the file name and exits 1.
