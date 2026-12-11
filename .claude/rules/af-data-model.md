---
paths:
  - "docs/data-model.md"
  - "docs/domain-model.md"
  - "docs/generated/schema.sql"
  - "docs/generated/data-model/**"
  - "docs/data-model-layout.json"
  - "contracts/**"
---
# Data model (generated from policies/data-model/POLICY.md – do not edit)

- GR-DATA-001 MUST: Table and column names are lower snake case, at most 63 bytes and no PostgreSQL reserved word, and so is every name generated from them.

  ```markdown
  # Incorrect
  | OrderNumber | Entity Number | no | AK1 | – | – | – | Number of the order. | GLOSSARY order |
  # Correct
  | order_num | Entity Number | no | AK1 | – | – | – | Number of the order printed on job cards. | GLOSSARY order |
  ```

- GR-DATA-002 MUST: An independent table's primary key is its single column `<table>_key` of domain Surrogate Key; a dependent table takes its parent's key into its primary key through an identifying relationship, an association's key is its two foreign keys and a subtype shares its supertype's key.

  ```markdown
  # Incorrect
  | order_id | Identifier | no | PK | – | – | – | Order number used as the key. | GLOSSARY order |
  # Correct
  | service_order_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the order. | – |
  ```

- GR-DATA-003 MUST: A foreign key column is named `<parent key>` or `<role>_<parent key>`, has the parent key's domain and belongs to exactly one relationship, whose cardinality matches its nullability.

  ```markdown
  # Incorrect
  | lead_user | Surrogate Key | yes | FK | – | – | – | The lead technician. | GLOSSARY order |
  # Correct
  | lead_technician_app_user_key | Surrogate Key | yes | FK | – | – | – | The technician who leads the work. | GLOSSARY order |
  ```

- GR-DATA-004 MUST: Every column has a domain of the catalogue, its name ends with that domain's suffix, and its constraints fit the domain; a product catalogue never changes a core domain's PostgreSQL type.

  ```markdown
  # Incorrect
  | order_status | text | no | – | – | – | – | Stage of the order. | GLOSSARY order |
  # Correct
  | order_status_code | Code | no | – | Order Status | – | – | Stage of the order in its lifecycle. | GLOSSARY order |
  ```

- GR-DATA-005 MUST: A word that has an abbreviation in the abbreviation list is always written abbreviated in a physical name.

  ```markdown
  # Incorrect
  | order_number | Entity Number | no | AK1 | – | – | – | Number of the order. | GLOSSARY order |
  # Correct
  | order_num | Entity Number | no | AK1 | – | – | – | Number of the order. | GLOSSARY order |
  ```

- GR-DATA-006 MUST: Every table has a kind, and the audit columns of its kind are generated, never written; a model with audit columns defines the user table.

  ```markdown
  # Incorrect
  Kind: transaction · Subject areas: Orders
  | created_at | Timestamp | no | – | – | – | – | When the row was created. | – |
  # Correct
  Kind: transaction · Subject areas: Orders
  ```

- GR-DATA-007 MUST: Every master table has the alternate key AK1 on its natural name or code.

  ```markdown
  # Incorrect
  | depot_name | Name | no | – | – | – | – | Name of the depot. | GLOSSARY order |
  # Correct
  | depot_name | Name | no | AK1 | – | – | – | Name of the depot, unique across the desk. | GLOSSARY order |
  ```

- GR-DATA-008 MUST: A closed list is a validation rule under `## Validation rules` with lower snake case values, bound to the columns that use it; there is no inline `enum(...)`, no rule without a column and no second rule for the same concept.

  ```markdown
  # Incorrect
  | order_status_code | enum(draft, done) | no | – | – | – | – | Stage of the order. | GLOSSARY order |
  # Correct
  | order_status_code | Code | no | – | Order Status | – | – | Stage of the order in its lifecycle. | GLOSSARY order |
  ```

- GR-DATA-009 MUST: Every table, column, relationship and validation rule has a real definition in ASCII punctuation: a table's says what a row is in at least 40 characters, a column's is more than its name.

  ```markdown
  # Incorrect
  **Depot** – Depot table.
  | depot_name | Name | no | AK1 | – | – | – | Depot Name | GLOSSARY order |
  # Correct
  **Depot** – A service location where vehicles are repaired, kept by administrators.
  | depot_name | Name | no | AK1 | – | – | – | Name of the depot, unique across the desk. | GLOSSARY order |
  ```

- GR-DATA-010 MUST: A table the API exposes says `Exposed: yes` and has exactly one public identifier `<table>_uid` (domain Public Identifier, Null `no`, an alternate key of its own); no other table has one, and no two columns of an exposed table map to the same API name (`id` for the public identifier, `<parent>Id` for a foreign key `<parent>_key`, camelCase otherwise).

  ```markdown
  # Incorrect
  Kind: transaction · Subject areas: Orders · Exposed: yes
  | service_order_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the order. | – |
  # Correct
  Kind: transaction · Subject areas: Orders · Exposed: yes
  | service_order_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the order. | – |
  | service_order_uid | Public Identifier | no | AK2 | – | – | – | Identifier of the order in the API. | – |
  ```

- GR-DATA-011 MUST: A supertype names its discriminator column, bound to a list rule, and whether its subtypes are exclusive; each subtype names its supertype, a discriminator value of that rule and has one subtype relationship to it.

  ```markdown
  # Incorrect
  Kind: subtype · Subject areas: Orders
  # Correct
  Kind: subtype · Subject areas: Orders · Supertype: service_task · Discriminator value: inspection
  ```

- GR-DATA-012 MUST: The generated files – `docs/generated/schema.sql` and the package under `docs/generated/data-model/` – equal the generators' output, and the package's physical datatypes equal those of `schema.sql`.

  ```text
  # Incorrect
  docs/generated/data-model/Model_Columns.csv edited by hand
  # Correct
  docs/data-model.md changed, then python3 scripts/data_model_ddl.py && python3 scripts/data_model_package.py
  ```

- GR-DATA-013 MUST: No property, parameter or path variable of `contracts/openapi.yaml` carries the name of a surrogate-key column, in snake or camel case.

  ```yaml
  # Incorrect
  /orders/{serviceOrderKey}:
  # Correct
  /orders/{serviceOrderUid}:
  ```

- GR-DATA-014 SHOULD: A quantity column has a unit-of-measure foreign key in its table, and an amount a currency code.

  ```markdown
  # Incorrect
  | weight_qty | Quantity | no | – | – | – | – | Weight of the part. | GLOSSARY order |
  # Correct
  | weight_qty | Quantity | no | – | – | – | – | Weight of the part, in the unit of weight_uom_key. | GLOSSARY order |
  | weight_uom_key | Surrogate Key | no | FK | – | – | – | Unit of measure of the weight. | GLOSSARY order |
  ```

- GR-DATA-015 SHOULD: A column that holds personal, special-category or confidential data says so in its Class, and a column that holds several lists each, comma-separated in the order personal, special, confidential (`special` alone, as it is personal data too).

  ```markdown
  # Incorrect
  | user_name | Name | no | – | – | – | – | Name of the user. | GLOSSARY order |
  | supplier_contact_name | Name | yes | – | – | – | confidential | The supplier's contact person, a trade secret. | GLOSSARY supplier |
  # Correct
  | user_name | Name | no | – | – | – | personal | Name of the user. | GLOSSARY order |
  | supplier_contact_name | Name | yes | – | – | – | personal, confidential | The supplier's contact person, a trade secret. | GLOSSARY supplier |
  ```

- GR-DATA-016 SHOULD: Examples and fixtures of a data model hold fictitious data only: no real people, organisations, systems or repository paths.

  ```text
  # Incorrect
  export.mart-path: the path of a real modelling repository
  # Correct
  export.mart-path: Models/Example/Service Order Desk
  ```

- GR-DATA-017 SHOULD: A change of a released model goes by expand and contract: add the new column or table, migrate the data, then remove the old one in a later release.

  ```text
  # Incorrect
  rename order_number to order_num in one migration
  # Correct
  add order_num, copy the values, switch readers, drop order_number in the next release
  ```

- GR-DATA-018 SHOULD: Binary content larger than about one megabyte lives outside the row, with a reference column in the model.

  ```markdown
  # Incorrect
  | report_file_bin | Binary | no | – | – | – | – | The rendered report of up to 50 MB. | GLOSSARY order |
  # Correct
  | report_file_id | Identifier | no | – | – | – | – | Key of the rendered report in the object store. | GLOSSARY order |
  ```

- GR-DATA-019 MUST: The logical and physical ER diagrams `<Model>_logical.svg` and `<Model>_physical.svg` in `docs/generated/data-model/` equal the output of `scripts/data_model_diagram.py` and pass its geometry lint: no overlapping boxes, no line through a box or a table name, no two lines on one segment, every line end on its table's border and no two ends at one point.

  ```text
  # Incorrect
  a table box dragged in an SVG editor; docs/generated/data-model/Service Order Desk_logical.svg edited by hand
  # Correct
  docs/data-model-layout.json pins the table's cell, then python3 scripts/data_model_diagram.py
  ```

- GR-DATA-020 SHOULD: Before handoff both diagrams are opened and checked by eye: every name readable inside its box, related tables next to each other, every line traceable from parent to child; where not, the placement file `docs/data-model-layout.json` moves the tables and the diagrams are regenerated.

  ```text
  # Incorrect
  the lint passes, so the diagrams were not opened
  # Correct
  both SVGs opened in a browser; the hub table pinned to the left edge in docs/data-model-layout.json; regenerated
  ```
