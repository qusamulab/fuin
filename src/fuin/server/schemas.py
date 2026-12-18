"""Pydantic response/request schemas exposed by the FastAPI server."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class PackedApp(BaseModel):
    app_id: str
    package_name: str
    apk_signature: str
    analysis: dict = Field(default_factory=dict)
    report: dict | None = None


class BuildDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tags: list[
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[^,\r\n]+$"
            ),
        ]
    ] = Field(default_factory=list, max_length=20)
    note: str = Field(default="", max_length=2000)
    favorite: bool = False

    @field_validator("tags")
    @classmethod
    def unique_tags(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))


class RetraceRequest(BaseModel):
    stack_trace: str = Field(min_length=1, max_length=65536, pattern=r"\S")


class AppInfo(BuildDetails):
    app_id: str
    package_name: str
    apk_signature: str
    analysis: dict | None = None
    has_mapping: bool = False
    created_at: str | None = None


class JobStatus(BaseModel):
    """Job progress, whether it came from the in-memory store or the DB."""

    job_id: str
    status: str
    step: str = ""
    pct: int = 0
    result: dict | None = None
    error: str | None = None


class JobAccepted(BaseModel):
    job_id: str


class StatusResponse(BaseModel):
    status: str


class MappingUploaded(StatusResponse):
    app_id: str
    size_bytes: int
