"""Pydantic response/request schemas exposed by the FastAPI server."""

from typing import Annotated, Literal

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


type Channel = Literal["qa", "staging", "production"]
type Stage = Literal["development", "qa", "staging", "production", "archived"]


class Promotion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Channel
    base_id: str | None = None


class LaunchReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    status: Literal["pass", "fail"]
    observed_seconds: int = Field(ge=1, le=120)
    launch_ms: int | None = Field(default=None, ge=0, le=2**31 - 1)


class ShareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minutes: int = Field(default=60, ge=1, le=10080)


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app_class: str = Field(default="", max_length=512)
    encrypt_native: bool = True
    encrypt_assets: bool = True
    encrypt_strings: bool = False
    root_detection: bool = False
    emulator_detection: bool = False
    exclude_files: list[Annotated[str, StringConstraints(max_length=1024)]] = Field(
        default_factory=list, max_length=10000
    )


class AppInfo(BuildDetails):
    stage: Stage = "development"
    launch_passed: bool | None = None
    published_at: str | None = None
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
