---
paths:
  - "contracts/**"
  - "api/app/**"
  - "api/migrations/**"
  - "api/scripts/**"
  - "api/tests/**"
  - "api/Dockerfile"
  - "api/Dockerfile.dockerignore"
  - "api/system-packages.txt"
---
# Api (generated from policies/api/POLICY.md – do not edit)

- GR-API-001 MUST: A fixed-precision decimal in the API is a string with a `pattern` that fixes its digits and decimal places, never a JSON number; the backend accepts only strings for it and serialises it as a string.

  ```yaml
  # Incorrect
  share:
    type: number
    format: decimal
  # Correct
  share:
    type: string
    format: decimal
    pattern: '^(100(\.0{1,3})?|[0-9]{1,2}(\.[0-9]{1,3})?)$'
  ```
