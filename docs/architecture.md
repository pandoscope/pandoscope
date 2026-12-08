# Architecture

Read [Pandoscope](glossary/pandoscope.md) and this document before touching code.

## The session-time reinset

[`pandoscope compose`](compose.md) composes a session's role when the session starts,
and a reviewer or an implementer gets its role from a waybill order ([orders.md](orders.md)).
These rules shape both:

- **A session never runs on a half-read order.**
  The order's schema is strict,
  and an order that does not fit it is an error that names every violated field.
- **A broken order turns red before anyone fires on it.**
  Waybill's pull request checks run `order check`,
  which uses the composer's own schema and name patterns.
- **An order's name reads one way only.**
  An underscore separates its parts and a hyphen stands only inside a part,
  so the pass `prose-opus` on the tier `sonnet` cannot be read as another pass on another tier.
- **Shortcodes have one source.**
  The waybill's `shortcodes.json` maps each shortcode to its repository,
  and a second shortcode map anywhere in the waybill fails every order.
- **One dispatcher per event.**
  The harness captures hook registration at startup, so a role cannot register hooks live.
  The environment registers one dispatcher per event instead,
  and the composer renders the role's hooks to the one file that the dispatcher reads at every fire.
- **An installed skill is a render.**
  The composer copies it whole from its source and marks the copy,
  so the next run can replace it whole and never touches a directory it did not write.
  Only the principal's safety switch takes such a directory over,
  and it sets the directory aside rather than deleting it ([compose.md](compose.md)).
