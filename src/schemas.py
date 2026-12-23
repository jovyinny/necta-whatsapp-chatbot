"""Schemas."""

from pydantic import BaseModel, Field, model_validator

from src.enums import ExamType
from src.results_catalog import FIRST_YEAR, LAST_YEAR, result_source
from src.settings import (
    SCHOOL_INDEX_NUMBER_PATTERN,
    is_private_centre,
)


class StudentResultQuerySchema(BaseModel):
    """Student Results."""

    school_index_number: str = Field(
        pattern=SCHOOL_INDEX_NUMBER_PATTERN,
    )
    student_index_number: str | None = Field(
        pattern=r"(\d{4})",
        default=None,
        description="Pass this when specific student results are to be retried",
    )
    exam_type: ExamType = Field(default=ExamType.ACSEE)
    exam_year: int = Field(default=2025, ge=FIRST_YEAR, le=LAST_YEAR)

    @model_validator(mode="after")
    def post_validation(self) -> "StudentResultQuerySchema":
        """Post Pydantic Validaton."""
        result_source(self.exam_type.value, self.exam_year)
        return self


class SchoolSearchQuerySchema(BaseModel):
    """Student Results."""

    exam_type: ExamType = Field(
        default=ExamType.ACSEE,
        description="National examination type",
    )
    exam_year: int = Field(default=2025, ge=FIRST_YEAR, le=LAST_YEAR)
    school_name: str = Field(min_length=1, description="School or center name")
    limit: int = Field(default=5, ge=1, le=50)

    @model_validator(mode="after")
    def post_validation(self) -> "SchoolSearchQuerySchema":
        """Post Validaton."""
        result_source(self.exam_type.value, self.exam_year)
        return self


class SchoolSearchResultsSchema(BaseModel):
    """Student Results."""

    index: str
    name: str
    is_private: bool = Field(default=False)
    region: str | None = Field(default=None, description="PSLE only")
    district: str | None = Field(default=None, description="PSLE only")

    @model_validator(mode="after")
    def post_validation(self) -> "SchoolSearchResultsSchema":
        """Post Validaton."""
        self.is_private = is_private_centre(self.index)
        return self


class GradeScoreSchema(BaseModel):
    """Divion Performance."""

    name: str
    count: int | None = Field(
        default=0,
    )


class PerformanceMetrics(BaseModel):
    """Performance Metrics."""

    male: list[GradeScoreSchema] | None = Field(
        default=None,
    )
    female: list[GradeScoreSchema] | None = Field(
        default=None,
    )
    total: list[GradeScoreSchema] | None = Field(
        default=None,
    )


# class studend results schema
class StudentSubjectSchema(BaseModel):
    """Student Subject schema."""

    name: str
    score: str


class StudentPerformanceSchema(BaseModel):
    """Student Result Schema."""

    index_number: str
    sex: str
    aggt: int | None = Field(
        default=None,
    )
    div: str | None = Field(
        default=None,
    )
    average_grade: str | None = Field(
        default=None,
        description="PSLE (STD 7) overall grade A-E; PSLE has no division/aggregate",
    )
    results: list[StudentSubjectSchema] | None = Field(
        default=None,
    )


class SchoolOverallPerformance(BaseModel):
    """Overall Performance."""

    examination_centre_region: str
    total_passed_candidates: int
    centre_gpa: float | None = Field(
        default=None,
    )
    centre_gpa_remarks: str | None = Field(
        default=None,
    )


class SubjectPerformanceSchema(BaseModel):
    """Subject Performance Schema."""

    code: str
    subject_name: str
    reg: int | None = Field(
        default=None,
    )
    sat: int | None = Field(
        default=None,
    )
    clean: int | None = Field(
        default=None,
    )
    passed: int | None = Field(
        alias="pass",
        default=None,
    )
    gpa: float | None = Field(
        default=None,
    )
    compentency_level: str | None = Field(
        default=None,
    )


class SchoolPerformanceSchema(BaseModel):
    """School Performance."""

    division_performance: list[GradeScoreSchema] | None = Field(
        default=None,
    )
    overall_performance: SchoolOverallPerformance | None = Field(
        default=None,
    )
    subjects_performance: list[SubjectPerformanceSchema] | None = Field(
        default=None,
    )


class SchoolResultsSchema(BaseModel):
    """School results Schema."""

    metrics: PerformanceMetrics | None = Field(
        default=None,
    )
    results: list[StudentPerformanceSchema] | None = Field(
        default=None,
    )
    index_number: str
    is_private: bool
    performance: SchoolPerformanceSchema | None = Field(
        default=None,
        description="Private centers never have performance",
    )

    @model_validator(mode="after")
    def post_validation(self) -> "SchoolResultsSchema":
        """Post validation."""
        if self.is_private:
            self.performance = None
        return self
