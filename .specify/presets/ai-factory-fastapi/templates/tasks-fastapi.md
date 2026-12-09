## Stack fastapi: tasks per user story

<!--
  ACTION REQUIRED when a story changes the backend: include these tasks in the story's
  phase above (with real paths and IDs), then delete this section. Order inside a
  story: canon, models and migration, repository, service, schemas and router, gates.
-->

- [ ] T### [US#] Canon: the operations of the story in `contracts/openapi.yaml` and the draft in `specs/<feature>/contracts/` (cite the FR)
- [ ] T### [US#] Models in `api/app/<domain>/models.py` and the migration in `api/migrations/versions/` (equal to `docs/generated/schema.sql`)
- [ ] T### [US#] Repository in `api/app/<domain>/repository.py` with tests marked `db`
- [ ] T### [US#] Service in `api/app/<domain>/service.py` with unit tests (rules and `DomainError` codes)
- [ ] T### [US#] Schemas and router in `api/app/<domain>/{schemas,router}.py`, included in `api/app/routes.py`
- [ ] T### [US#] Upstream client in `api/app/integrations/<upstream>/` and its entry in `contracts/upstreams.yaml` (only when the story calls one)
- [ ] T### [US#] `ruff`, `mypy`, `lint-imports`, `pytest` and `scripts.db_checks` green in `api/`; the contract gates pass
