"""Typed records for the current corpus and the planned source catalog."""
from itertools import pairwise
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, AnyHttpUrl, BaseModel, ConfigDict, Field, TypeAdapter, model_validator
from pydantic.alias_generators import to_camel


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("must contain non-whitespace characters")
    return value


http_url = TypeAdapter(AnyHttpUrl)


def check_http_url(value: str) -> str:
    # Keep the supplied spelling while validating the link.
    http_url.validate_python(value)
    return value


NonBlank = Annotated[str, AfterValidator(nonblank)]
WebUrl = Annotated[NonBlank, AfterValidator(check_http_url)]
BookNumber = Annotated[int, Field(ge=1, le=20)]
PositiveNumber = Annotated[int, Field(ge=1)]
SourceId = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
Language = Literal["en", "zh-Hans", "zh-Hant"]
ReuseStatus = Literal["unverified", "public_domain", "licensed", "permission_required"]


def is_publishable(item: dict) -> bool:
    rights = item.get("rights")
    return isinstance(rights, dict) and rights.get("reuseStatus") in {"public_domain", "licensed"}


class CorpusModel(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", alias_generator=to_camel, serialize_by_alias=True
    )


class SourceCitation(CorpusModel):
    title: NonBlank
    citation: NonBlank
    url: WebUrl | None = None
    edition: str | None = None


class Rights(CorpusModel):
    reuse_status: ReuseStatus
    license: NonBlank | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def require_license(self) -> Self:
        if self.reuse_status == "licensed" and self.license is None:
            raise ValueError("licensed material requires a license")
        return self


class TextVariants(CorpusModel):
    simplified: NonBlank | None = None
    pinyin: NonBlank | None = None


class OriginalText(CorpusModel):
    language: Literal["zh"]
    script: Literal["Hant"]
    text_type: Literal["classical_chinese"]
    text: NonBlank
    source: SourceCitation
    variants: TextVariants | None = None


class Translation(CorpusModel):
    id: NonBlank
    language: Language
    text: NonBlank
    translator: NonBlank
    source: SourceCitation
    rights: Rights


class Commentary(CorpusModel):
    id: NonBlank
    kind: Literal["scholarly_interpretation", "project_explanation", "modern_application"]
    language: Language
    text: NonBlank
    author: NonBlank
    source: SourceCitation | None = None
    rights: Rights | None = None
    context: str | None = None

    @model_validator(mode="after")
    def require_scholarly_attribution(self) -> Self:
        if self.kind == "scholarly_interpretation" and (self.source is None or self.rights is None):
            raise ValueError("scholarly interpretation requires source and rights")
        return self


class Passage(CorpusModel):
    id: Annotated[str, Field(pattern=r"^analects\.[0-9]{2}\.[0-9]{2}$")]
    number: PositiveNumber
    original: OriginalText
    translations: list[Translation]
    commentary: list[Commentary]
    themes: list[Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]]


class BookTitle(CorpusModel):
    chinese: NonBlank
    english: NonBlank | None = None
    pinyin: NonBlank | None = None


class BookInfo(CorpusModel):
    id: Annotated[str, Field(pattern=r"^analects\.book\.[0-9]{2}$")]
    number: BookNumber
    title: BookTitle


class BookRecord(CorpusModel):
    schema_version: Literal[1]
    book: BookInfo
    passages: Annotated[list[Passage], Field(min_length=1)]


class SourceRights(CorpusModel):
    status: ReuseStatus
    basis: NonBlank
    reference: WebUrl | None = None


class SourceEdition(CorpusModel):
    id: SourceId
    title: NonBlank
    edition: NonBlank
    contributors: Annotated[list[NonBlank], Field(min_length=1)]
    url: WebUrl
    snapshot_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    rights: SourceRights


class LineRange(CorpusModel):
    start: PositiveNumber
    end: PositiveNumber

    @model_validator(mode="after")
    def ordered_endpoints(self) -> Self:
        if self.end < self.start:
            raise ValueError("end line precedes start line")
        return self


class SourceRef(CorpusModel):
    source_id: SourceId
    locator: NonBlank
    line_ranges: Annotated[list[LineRange], Field(min_length=1)]

    @model_validator(mode="after")
    def ordered_line_ranges(self) -> Self:
        if any(current.start <= previous.end for previous, current in pairwise(self.line_ranges)):
            raise ValueError("line ranges must be ascending and non-overlapping")
        return self
