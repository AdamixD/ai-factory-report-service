# Secrets (generated from policies/secrets/POLICY.md – do not edit)

- GR-SEC-001 MUST: Secret values are never committed, in code, config, tests or docs; code reads them from environment variables or a secret store.

  ```python
  # Incorrect
  PAYMENT_API_KEY = "sk_live_<real-key>"
  # Correct
  PAYMENT_API_KEY = os.environ["PAYMENT_API_KEY"]
  ```

- GR-SEC-002 MUST: Only `.env.example` with placeholder values is committed; every other `.env` file stays git-ignored.

  ```text
  # Incorrect (tracked files)
  .env
  .env.local
  # Correct (tracked files)
  .env.example   # PAYMENT_API_KEY=<set-me>
  ```

- GR-SEC-003 SHOULD: A secret that reached a commit, log, ticket or chat is reported to its owner for revocation and rotation.

  ```text
  # Incorrect
  Removed the key from the last commit; done.
  # Correct
  The key was pushed in a1b2c3d; revoke and rotate PAYMENT_API_KEY before anything else.
  ```

- GR-SEC-004 SHOULD: Commands and tool output show secret names and presence, not values.

  ```bash
  # Incorrect
  echo "$PAYMENT_API_KEY"
  # Correct
  test -n "$PAYMENT_API_KEY" && echo "PAYMENT_API_KEY is set"
  ```
