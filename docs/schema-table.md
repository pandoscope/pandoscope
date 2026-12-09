# `pandoscope schema table DOC...`

A doc that describes a JSON schema gets its table of fields from the schema,
so the table cannot drift from the schema it copies.
The command writes the table into the doc,
and with `--check` it fails when a table is not what it would write.
It runs in any repository.

## Markers

The doc marks where a table goes with a pair of comment lines that name the schema:

```markdown
<!-- schema-table: ../src/pandoscope/reinset/schemas/order.json -->
<!-- /schema-table: ../src/pandoscope/reinset/schemas/order.json -->
```

- Each marker stands on a line of its own,
  and the path is relative to the doc, as the target of a link is.
- The command replaces everything between the two lines.
  A note there says that the table is generated.
- A marker inside a code fence is text.

## The tables

The first table has one row per top-level field of the schema:
the field's name, whether the schema's `required` list holds it, and its `description`.
A field that is a `$ref` without a `description` of its own takes its target's.
A `$ref` to another file resolves against the schema's own folder.

A field whose value is an object with `properties`, or a list of such objects,
gets a table of its own after its parent's.
The parent's row links to it,
and its heading stands one level below the heading above the markers.
The heading names the field's path and the schema's file,
so two schemas in one doc keep their tables apart.

## Options and exit codes

`--check` writes nothing.

| Exit | When |
| --- | --- |
| 0 | every table is current, or the command wrote it |
| 1 | with `--check`: a table is not current; the output names the doc and the schema |
| 2 | a marker has no partner, stands inside another pair, or names a missing schema; a field has no `description`; a `$ref` points at nothing |

An exit 2 names the doc and the marker's line,
or the schema and the field.

## The hook

The `schema-table` hook in `.pre-commit-config.local.yaml` runs `--check` over the docs it names on every commit,
so a schema change without a regenerated doc fails the commit.
A new doc with markers joins the hook's list.
