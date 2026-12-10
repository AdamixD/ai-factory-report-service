"""Schemas of a report (contracts/openapi.yaml, Report), built from the row of `report`."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.reports import models
from app.reports.retention import Reading


class Report(BaseModel):
    """A report: its metadata; the file is downloaded with downloadReportFile (US-03)."""

    model_config = ConfigDict(extra="forbid", serialize_by_alias=True, validate_by_name=True)

    id: uuid.UUID = Field(alias="id", json_schema_extra={"readOnly": True})
    report_type_code: Literal["recipe_card", "bill_of_materials"] = Field(alias="reportTypeCode")
    format_code: Literal["pdf", "csv"] = Field(alias="formatCode")
    template_version_num: str = Field(alias="templateVersionNum", pattern=r"^[1-9][0-9]*$")
    acceptance_ts: datetime = Field(alias="acceptanceTs")
    report_status_code: Literal["queued", "generating", "available", "failed", "expired"] = Field(
        alias="reportStatusCode"
    )
    generation_ts: datetime | None = Field(alias="generationTs")
    expiry_ts: datetime | None = Field(alias="expiryTs")
    page_cnt: int | None = Field(alias="pageCnt", ge=1)
    file_name: str = Field(alias="fileName", min_length=1, max_length=200)
    error_code: Literal["generation_timeout", "file_too_large", "generation_failed"] | None = Field(
        alias="errorCode"
    )

    @classmethod
    def from_row(cls, row: models.Report, reading: Reading | None = None) -> Report:
        """The response for `row`; a read's `reading` (its state and error code now) overrides the stored ones."""
        status_code = reading.state.value if reading is not None else row.report_status_code
        error_code = reading.error_code if reading is not None else row.error_code
        return cls.model_validate(
            {
                "id": row.report_uid,
                "reportTypeCode": row.report_type_code,
                "formatCode": row.format_code,
                "templateVersionNum": row.template_version_num,
                "acceptanceTs": row.acceptance_ts,
                "reportStatusCode": status_code,
                "generationTs": row.generation_ts,
                "expiryTs": row.expiry_ts,
                "pageCnt": row.page_cnt,
                "fileName": row.file_name,
                "errorCode": error_code,
            }
        )
