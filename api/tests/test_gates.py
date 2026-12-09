"""The contract gates and the schema comparison (ADR-0050, ADR-0039; core spec 195 and T-29).

Managed by ai-factory-core (stack package `fastapi`): do not edit. The gates run without the
application or oasdiff here: the export and oasdiff are replaced, the documents are small.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import types
from pathlib import Path
from typing import Any, Literal

import pytest
import yaml
from fastapi import FastAPI
from pydantic import BaseModel, Field, GetJsonSchemaHandler, RootModel
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from scripts import gates, schema_compare
from tests.contract import conftest as contract

PROBLEM = {"$ref": "#/components/schemas/Problem"}


def operation(role: str, **extra: object) -> dict[str, Any]:
    return {
        "operationId": f"op{role.replace('.', '')}",
        "security": [{"oauth2": [role]}],
        "responses": {"200": {"description": "ok"}},
        **extra,
    }


def canon_document(**paths: dict[str, Any]) -> dict[str, Any]:
    return {
        "openapi": "3.1.1",
        "info": {"title": "t", "version": "0.1.0"},
        "paths": {path.replace("_", "/"): item for path, item in paths.items()},
        "components": {
            "schemas": {"Problem": {"type": "object"}, "Thing": {"type": "object"}},
            "securitySchemes": {
                "oauth2": {
                    "type": "oauth2",
                    "flows": {
                        "clientCredentials": {
                            "tokenUrl": "https://login.example/token",
                            "scopes": {"Thing.Reader": "read things", "Thing.Author": "write things"},
                        }
                    },
                }
            },
        },
    }


@pytest.fixture
def stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The roadmap the gates read the stage from (`- Current: P<n>`)."""
    roadmap = tmp_path / "roadmap.md"
    monkeypatch.setattr(gates, "ROADMAP", roadmap)
    return roadmap


def at_stage(roadmap: Path, current: str) -> None:
    roadmap.write_text(f"# Roadmap\n\n## Stage\n- Current: {current}\n", encoding="utf-8")


@pytest.fixture
def no_canon(tmp_path: Path, stage: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(gates, "CANON", tmp_path / "openapi.yaml")
    return stage


def test_the_gates_skip_only_while_nothing_is_exposed(
    no_canon: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gates, "exported", lambda: {"paths": {}})
    assert gates.precondition() == "skip"


def test_a_path_without_a_canon_fails(no_canon: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "exported", lambda: {"paths": {"/v1/things": {}}})
    assert "1 path(s) but contracts/openapi.yaml does not exist" in str(gates.precondition())


def test_from_stage_p4_a_missing_canon_fails(no_canon: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "exported", lambda: {"paths": {}})
    at_stage(no_canon, "P4")
    assert "stage P4: a product that provides api needs contracts/openapi.yaml" in str(gates.precondition())
    at_stage(no_canon, "P3")
    assert gates.precondition() == "skip"


# Planned operations (T-29, #311)


def test_planned_operations_and_their_marker_problems() -> None:
    canon = canon_document(
        _v1_things={
            "get": operation("Thing.Reader", **{"x-planned": "US-05"}),
            "post": operation("Thing.Author"),
        },
        _v1_other={"x-planned": "T-1", "get": operation("Thing.Reader", **{"x-planned": "later"})},
    )
    found, problems = gates.planned(canon)
    assert found == [("GET", "/v1/things", "US-05"), ("GET", "/v1/other", "later")]
    assert problems == [
        "/v1/other: x-planned belongs to an operation, not to the path",
        "GET /v1/other: x-planned is 'later', not a roadmap item (US-<nn> or T-<nn>)",
    ]


def test_dropping_planned_operations_drops_the_paths_they_empty() -> None:
    canon = canon_document(
        _v1_things={
            "get": operation("Thing.Reader", **{"x-planned": "US-05"}),
            "post": operation("Thing.Author"),
        },
        _v1_other={"parameters": [], "get": operation("Thing.Reader", **{"x-planned": "T-2"})},
    )
    assert gates.drop_planned(canon)["paths"] == {"/v1/things": {"post": operation("Thing.Author")}}


class Oasdiff:
    """Stands in for oasdiff: records the documents it would compare and reports no difference."""

    def __init__(self) -> None:
        self.files: dict[str, dict[str, Any]] = {}

    def __call__(self, *args: str, files: dict[str, dict[str, Any]]) -> subprocess.CompletedProcess[str]:
        self.files = copy.deepcopy(files)
        return subprocess.CompletedProcess(list(args), 0, "", "")


@pytest.fixture
def structure(tmp_path: Path, stage: Path, monkeypatch: pytest.MonkeyPatch) -> Oasdiff:
    monkeypatch.setattr(gates, "CANON", tmp_path / "openapi.yaml")
    monkeypatch.setattr(gates, "ALLOWLIST", tmp_path / "contract-allowlist.yaml")
    fake = Oasdiff()
    monkeypatch.setattr(gates, "oasdiff", fake)
    return fake


def write_canon(canon: dict[str, Any]) -> None:
    gates.CANON.write_text(yaml.safe_dump(canon), encoding="utf-8")


def export_of(canon: dict[str, Any]) -> dict[str, Any]:
    """FastAPI's export of an application that builds every unplanned operation of the canon."""
    export = gates.drop_planned(copy.deepcopy(canon))
    export["openapi"] = "3.1.0"
    scheme = export["components"]["securitySchemes"]["oauth2"]["flows"]["clientCredentials"]
    scheme.update(tokenUrl="https://identity-provider.invalid/token", scopes={})
    export["components"]["schemas"].pop("Thing")
    return export


def test_gate_1_leaves_planned_operations_and_their_schemas_out(
    structure: Oasdiff, monkeypatch: pytest.MonkeyPatch
) -> None:
    planned = operation("Thing.Author", **{"x-planned": "US-05"})
    planned["responses"]["200"]["content"] = {
        "application/json": {"schema": {"$ref": "#/components/schemas/Thing"}}
    }
    reader = operation("Thing.Reader")
    reader["responses"]["401"] = {"content": {"application/problem+json": {"schema": PROBLEM}}}
    canon = canon_document(_v1_things={"get": reader, "post": planned})
    write_canon(canon)
    monkeypatch.setattr(gates, "exported", lambda: export_of(canon))
    assert gates.gate_structure() == []
    compared = structure.files["canon.json"]
    assert list(compared["paths"]["/v1/things"]) == ["get"]
    assert set(compared["components"]["schemas"]) == {"Problem"}
    assert compared["openapi"] == structure.files["export.json"]["openapi"] == "3.1.1"
    assert (
        structure.files["export.json"]["components"]["securitySchemes"]
        == (canon["components"]["securitySchemes"])
    )


def test_a_planned_operation_the_application_exposes_fails(
    structure: Oasdiff, monkeypatch: pytest.MonkeyPatch
) -> None:
    canon = canon_document(
        _v1_things={
            "get": operation("Thing.Reader", **{"x-planned": "US-05"}),
            "post": operation("Thing.Author"),
        }
    )
    write_canon(canon)
    export = export_of(canon)
    export["paths"]["/v1/things"]["get"] = operation("Thing.Reader")
    monkeypatch.setattr(gates, "exported", lambda: export)
    assert gates.gate_structure() == [
        "gate 1 (structure): GET /v1/things is planned (US-05) but the application exposes it; "
        "remove its x-planned marker in the pull request that builds it"
    ]


def test_with_every_operation_planned_nothing_is_compared_or_called(
    structure: Oasdiff, monkeypatch: pytest.MonkeyPatch
) -> None:
    canon = canon_document(_v1_things={"get": operation("Thing.Reader", **{"x-planned": "US-05"})})
    canon["components"]["securitySchemes"]["oauth2"]["flows"]["clientCredentials"]["scopes"].pop(
        "Thing.Author"
    )
    write_canon(canon)
    monkeypatch.setattr(gates, "exported", lambda: {"openapi": "3.1.0", "info": {}, "paths": {}})
    assert gates.gate_structure() == []
    assert structure.files["canon.json"]["paths"] == {}
    assert structure.files["canon.json"]["components"] == {"schemas": {}, "securitySchemes": {}}
    ran: list[object] = []
    monkeypatch.setattr("subprocess.run", lambda *a, **k: ran.append(a))
    assert gates.gate_behaviour(full=False) == []
    assert ran == []


def test_at_p5_every_marker_fails(structure: Oasdiff, stage: Path) -> None:
    write_canon(canon_document(_v1_things={"get": operation("Thing.Reader", **{"x-planned": "US-05"})}))
    at_stage(stage, "P4")
    assert gates.final_stage_markers() == []
    at_stage(stage, "P5")
    assert gates.final_stage_markers() == [
        "stage P5: GET /v1/things is still planned (US-05); build it or remove it from the canon"
    ]


# Roles as the oauth2 scopes (T-29, #325, GR-AUTH-004)


def test_the_roles_must_be_the_scopes_of_the_canon(
    structure: Oasdiff, monkeypatch: pytest.MonkeyPatch
) -> None:
    canon = canon_document(_v1_things={"get": operation("Thing.Reader")})
    write_canon(canon)
    export = export_of(canon)
    export["paths"]["/v1/things"]["post"] = operation("Thing.Owner")
    monkeypatch.setattr(gates, "exported", lambda: export)
    assert gates.gate_structure() == [
        "gate 1 (structure): role Thing.Owner: required by the application, not a scope of the canon's oauth2 "
        "(GR-AUTH-004)",
        "gate 1 (structure): scope Thing.Author of the canon's oauth2: no operation of the canon requires it "
        "(GR-AUTH-004)",
    ]


def test_normalisation_keeps_the_operations_security_for_oasdiff(
    structure: Oasdiff, monkeypatch: pytest.MonkeyPatch
) -> None:
    canon = canon_document(_v1_things={"get": operation("Thing.Reader"), "post": operation("Thing.Author")})
    write_canon(canon)
    export = export_of(canon)
    export["paths"]["/v1/things"]["get"]["security"] = [{"oauth2": ["Thing.Author"]}]
    monkeypatch.setattr(gates, "exported", lambda: export)
    gates.gate_structure()
    assert structure.files["export.json"]["paths"]["/v1/things"]["get"]["security"] == [
        {"oauth2": ["Thing.Author"]}
    ]


# Forms without meaning (T-29, #316)


@pytest.mark.parametrize("keyword", ["anyOf", "oneOf"])
@pytest.mark.parametrize("null_first", [True, False])
def test_a_nullable_folds_in_either_order(keyword: str, null_first: bool) -> None:
    ref, typed, null = (
        {"$ref": "#/components/schemas/Thing"},
        {"type": "string", "maxLength": 3},
        {"type": "null"},
    )
    for member, expected in (
        (ref, {"anyOf": [ref, null], "description": "d"}),
        (typed, {"type": ["string", "null"], "maxLength": 3, "description": "d"}),
    ):
        members = [null, member] if null_first else [member, null]
        assert gates.normalise({keyword: members, "description": "d", "default": None}) == expected


def test_a_union_of_two_members_and_null_stays() -> None:
    union = {"oneOf": [{"type": "string"}, {"type": "integer"}, {"type": "null"}]}
    assert gates.normalise(union) == union


def test_path_level_parameters_move_into_each_operation() -> None:
    shared = {"name": "thingId", "in": "path", "required": True, "schema": {"type": "string"}}
    own = {"name": "thingId", "in": "path", "required": True, "schema": {"type": "integer"}}
    query = {"name": "q", "in": "query", "schema": {"type": "string"}}
    document = {
        "paths": {
            "/v1/things/{thingId}": {
                "parameters": [shared, query],
                "get": {"responses": {}},
                "put": {"parameters": [own], "responses": {}},
            }
        }
    }
    item = gates.lift_parameters(document)["paths"]["/v1/things/{thingId}"]
    assert "parameters" not in item
    assert item["get"]["parameters"] == [shared, query]
    assert item["put"]["parameters"] == [own, query]


def test_a_canon_without_schemas_still_drops_unused_security_schemes() -> None:
    document = {"paths": {}, "components": {"securitySchemes": {"oauth2": {"type": "oauth2"}}}}
    assert gates.reachable(document)["components"] == {"securitySchemes": {}}


class SalesReport(BaseModel):
    report_type: Literal["sales"] = Field(alias="reportType")


class Report(RootModel[SalesReport]):
    """af-fastapi's pattern for a union the canon names, with one member today."""

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        member = {"$ref": handler(schema)["$ref"]}
        mapping = {"sales": member["$ref"]}
        return {"oneOf": [member], "discriminator": {"propertyName": "reportType", "mapping": mapping}}


def test_the_single_member_union_pattern_exports_the_canons_form() -> None:
    """The pattern af-fastapi documents (T-29, #316): FastAPI exports the canon's oneOf."""
    app = FastAPI(separate_input_output_schemas=False)

    @app.get("/v1/reports/latest")
    def latest() -> Report:
        return Report(SalesReport(reportType="sales"))

    schemas = app.openapi()["components"]["schemas"]
    ref = "#/components/schemas/SalesReport"
    assert schemas["Report"] == {
        "oneOf": [{"$ref": ref}],
        "discriminator": {"propertyName": "reportType", "mapping": {"sales": ref}},
    }
    assert "SalesReport" in schemas


def test_only_a_31_patch_version_is_taken_from_the_canon() -> None:
    assert gates.align_export({"openapi": "3.1.1"}, {"openapi": "3.1.0"})["openapi"] == "3.1.1"
    assert gates.align_export({"openapi": "3.0.3"}, {"openapi": "3.1.0"})["openapi"] == "3.1.0"


# Schema comparison (ADR-0039; T-29)


def test_the_schema_comparison_tells_identity_kinds_apart() -> None:
    assert schema_compare.identity({"always": True, "start": 1}) == "always"
    assert schema_compare.identity({"always": False, "start": 1}) == "by default"
    assert schema_compare.identity(None) is None
    rest: dict[str, object] = {
        part: () for part in ("primary key", "foreign keys", "unique", "checks", "indexes")
    }
    always: dict[str, dict[str, object]] = {
        "t": {"columns": {"t_key": ("BIGINT", False, "None", "always")}, **rest}
    }
    by_default: dict[str, dict[str, object]] = {
        "t": {"columns": {"t_key": ("BIGINT", False, "None", "by default")}, **rest}
    }
    assert schema_compare.differences(always, by_default) == [
        "table t, column t_key: schema.sql has ('BIGINT', False, 'None', 'always'), "
        "the migrations have ('BIGINT', False, 'None', 'by default')"
    ]


def test_the_model_may_run_ahead_of_the_first_migration_until_p5(
    tmp_path: Path, stage: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    schema = tmp_path / "schema.sql"
    schema.write_text("CREATE TABLE thing (thing_key bigint);\n", encoding="utf-8")
    monkeypatch.setattr(schema_compare, "SCHEMA", schema)
    monkeypatch.setattr(schema_compare, "model_tables", list)
    monkeypatch.setattr(schema_compare, "migrations", list)
    at_stage(stage, "P3")
    assert schema_compare.main() == 0
    assert "the data model runs ahead of the code" in capsys.readouterr().out
    at_stage(stage, "P5")
    assert schema_compare.main() == 1
    assert "stage P5: docs/generated/schema.sql exists but there is no migration" in capsys.readouterr().err


# Gate 3's product hook (T-29): the managed conftest calls tests/contract/overrides.py


def test_gate_3_applies_the_products_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    applied: list[FastAPI] = []
    module = types.ModuleType(contract.OVERRIDES)
    module.__dict__["apply"] = applied.append
    monkeypatch.setitem(sys.modules, contract.OVERRIDES, module)
    app = FastAPI()
    contract.apply_overrides(app)
    assert applied == [app]


def test_gate_3_reports_a_broken_import_inside_the_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(name: str, *args: object, **kwargs: object) -> object:
        raise ModuleNotFoundError("No module named 'missing_dependency'", name="missing_dependency")

    monkeypatch.setattr("importlib.import_module", broken)
    with pytest.raises(ModuleNotFoundError, match="missing_dependency"):
        contract.apply_overrides(FastAPI())


def test_gate_3_runs_without_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, contract.OVERRIDES, None)
    contract.apply_overrides(FastAPI())  # a missing module is no error


# Gate 3 and invariant refusals (core #403): a 422 with an invariant's errorCode is the canon's answer


def invariant_canon() -> dict[str, Any]:
    """`createCard` refuses a card whose shares do not sum to 100 (an invariant on the schema,
    reached through two `$ref`s); `createNote` declares no invariant; `Line` refers to itself."""
    document = canon_document(
        _v1_cards={
            "post": operation(
                "Thing.Author",
                operationId="createCard",
                requestBody={"$ref": "#/components/requestBodies/CardCreate"},
                responses={"201": {"description": "ok"}, "422": {"description": "no"}},
            )
        },
        _v1_notes={
            "post": operation(
                "Thing.Author",
                operationId="createNote",
                requestBody={
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Line"}}}
                },
                responses={
                    "201": {
                        "description": "ok",
                        "content": {"application/json": {"schema": {"x-invariants": ["shares-sum"]}}},
                    }
                },
            )
        },
    )
    document["components"]["requestBodies"] = {
        "CardCreate": {
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/CardCreate"}}}
        }
    }
    document["components"]["schemas"].update(
        {
            "CardCreate": {
                "type": "object",
                "x-invariants": ["shares-sum"],
                "properties": {"items": {"type": "array", "items": {"$ref": "#/components/schemas/Line"}}},
            },
            "Line": {
                "type": "object",
                "properties": {
                    "percent": {"type": "string", "x-invariants": ["share"]},
                    "next": {"$ref": "#/components/schemas/Line"},
                },
            },
        }
    )
    return document


@pytest.fixture
def vectors(tmp_path: Path) -> Path:
    for name, codes in (("shares-sum", ["shares-not-100"]), ("share", ["share-format", "share-type"])):
        cases = [{"name": "ok", "input": "1", "valid": True}] + [
            {"name": code, "input": "x", "valid": False, "errorCode": code} for code in codes
        ]
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"invariant": name, "rules": ["BR-01"], "cases": cases}), encoding="utf-8"
        )
    return tmp_path


def problem(*codes: str) -> dict[str, Any]:
    errors = [{"pointer": "", "code": code, "detail": "no"} for code in codes]
    return {"type": "about:blank", "title": "Unprocessable Content", "status": 422, "errors": errors}


def refusal(path: str, status: int, body: object, vectors: Path) -> bool:
    document = invariant_canon()
    return contract.invariant_refusal(document["paths"][path]["post"], document, status, body, vectors)


def test_gate_3_reads_the_invariants_of_the_request_body_through_refs() -> None:
    document = invariant_canon()
    card, note = document["paths"]["/v1/cards"]["post"], document["paths"]["/v1/notes"]["post"]
    assert contract.declared_invariants(card["requestBody"], document) == {"shares-sum", "share"}
    # a response schema's invariant is not the request's; a $ref to itself is followed once
    assert contract.declared_invariants(note["requestBody"], document) == {"share"}


@pytest.mark.parametrize("codes", [("shares-not-100",), ("share-format", "shares-not-100"), ("share-type",)])
def test_gate_3_accepts_a_422_with_the_invariants_error_codes(vectors: Path, codes: tuple[str, ...]) -> None:
    assert refusal("/v1/cards", 422, problem(*codes), vectors)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        pytest.param(422, problem("string_too_short"), id="another code"),
        pytest.param(422, problem("shares-not-100", "string_too_short"), id="one code of many"),
        pytest.param(422, problem(), id="no errors"),
        pytest.param(
            422, {"type": "about:blank", "status": 422, "code": "shares-not-100"}, id="code outside errors"
        ),
        pytest.param(422, [problem("shares-not-100")], id="not a problem"),
        pytest.param(422, problem("ok"), id="a valid case's name"),
        pytest.param(400, problem("shares-not-100"), id="another status"),
    ],
)
def test_gate_3_rejects_every_other_refusal(vectors: Path, status: int, body: object) -> None:
    assert not refusal("/v1/cards", status, body, vectors)


def test_gate_3_rejects_a_refusal_the_operation_does_not_declare(vectors: Path) -> None:
    # createNote reaches only `share` (through `Line`); `shares-sum` is on its response
    assert not refusal("/v1/notes", 422, problem("shares-not-100"), vectors)
    assert refusal("/v1/notes", 422, problem("share-format"), vectors)


def test_gate_3_rejects_an_invariant_without_its_vector_file(vectors: Path) -> None:
    (vectors / "shares-sum.json").unlink()
    (vectors / "share.json").write_text("not json", encoding="utf-8")
    assert not refusal("/v1/cards", 422, problem("shares-not-100"), vectors)
    assert not refusal("/v1/cards", 422, problem("share-format"), vectors)
