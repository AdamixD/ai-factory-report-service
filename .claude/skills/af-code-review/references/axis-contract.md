# Axis `contract` – is the API contract still honoured?

Selected when a changed path matches class `contract` in
`.factory/file-classes.json`. Inputs: the range and the feature's spec, plan
and tasks (or the description). Compare each changed contract file at the merge
base and at HEAD (`git show <merge-base>:<path>` and `git show HEAD:<path>`).

The canon is `contracts/openapi.yaml` (core NFR-09); drafts live under
`specs/<feature>/contracts/`.

Check, citing the ID:

1. **Breaking changes.** A removed operation, path, response, field or enum
   value; a narrowed type or format; a new required request field or parameter;
   a changed status code or media type. Each is P0 unless the change raises the
   major version of `info.version` (from 1.0.0 on) or an accepted ADR or the
   spec's clarifications decide it; in 0.x a breaking change is allowed but must
   be named in the spec (P1 if not).
2. **Version.** Any change to the canon bumps `info.version` (major for a
   breaking change, minor for an addition, patch for a description fix).
   Missing bump: P1.
3. **Canon and drafts.** A draft under `specs/<feature>/contracts/` that the
   feature implements is mirrored in the canon (core NFR-09); the canon is not
   changed without a matching spec item. Mismatch: P1.
4. **Consumers.** The spec or plan names who consumes a changed operation
   (UI, another service); a breaking change without named consumers: P1.
5. **Requirements.** New operations trace to an FR; an operation without one:
   P1 (`spec` judges the FR itself).

Not this axis: whether the contract validates (CI `Contract`).
