from enum import StrEnum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class FindingBase(BaseModel):
    file: str
    start_line: int | None = None
    end_line: int | None = None
    evidence: str
    severity: Severity
    confidence: Confidence
    title: str
    explanation: str
    suggestion: str


class SecurityCategory(StrEnum):
    SQL_INJECTION = "sql_injection"
    HARDCODED_SECRET = "hardcoded_secret"
    UNSAFE_INPUT = "unsafe_input"
    EXPOSED_CREDENTIAL = "exposed_credential"
    OTHER_SECURITY = "other_security"


class PerformanceCategory(StrEnum):
    ALGORITHMIC_COMPLEXITY = "algorithmic_complexity"
    IO_IN_LOOP = "io_in_loop"
    BLOCKING_CALL = "blocking_call"
    UNBOUNDED_MEMORY = "unbounded_memory"
    SCALABILITY = "scalability"
    OTHER_PERFORMANCE = "other_performance"


class CodeQualityCategory(StrEnum):
    NAMING = "naming"
    READABILITY = "readability"
    DESIGN = "design"
    DUPLICATION = "duplication"
    MAGIC_VALUE = "magic_value"
    ERROR_HANDLING = "error_handling"
    MAINTAINABILITY = "maintainability"
    OTHER_QUALITY = "other_quality"


class SecurityFinding(FindingBase):
    category: SecurityCategory


class PerformanceFinding(FindingBase):
    category: PerformanceCategory


class CodeQualityFinding(FindingBase):
    category: CodeQualityCategory = Field(
        description="magic_value: an unexplained number in a calculation or threshold. "
        "error_handling: code that catches an error and hides it. duplication: logic written twice. "
        "naming: unclear names. design: a function doing too much, or hidden side effects. "
        "maintainability: dead or commented-out code."
    )


class SecurityReport(BaseModel):
    findings: list[SecurityFinding] = Field(default_factory=list)


class PerformanceReport(BaseModel):
    findings: list[PerformanceFinding] = Field(default_factory=list)


class CodeQualityReport(BaseModel):
    findings: list[CodeQualityFinding] = Field(default_factory=list)


# --- Per-agent result envelope: one agent failing never hides the others. ---


class AgentStatus(StrEnum):
    OK = "ok"
    ERROR = "error"


class ErrorCode(StrEnum):
    QUOTA_EXHAUSTED = "quota_exhausted"  # HTTP 429 from the free tier; never retried
    MODEL_ERROR = "model_error"  # other API errors, after at most one retry
    INVALID_OUTPUT = "invalid_output"  # response did not match the report schema
    NO_OUTPUT = "no_output"  # agent finished without writing its report
    INTERNAL_ERROR = "internal_error"  # anything else


class AgentError(BaseModel):
    code: ErrorCode
    message: str


ReportT = TypeVar("ReportT", bound=BaseModel)


class AgentResult(BaseModel, Generic[ReportT]):
    """status=ok carries a report (empty findings = no issues); status=error carries an error.

    suppressed lists findings the scope check removed from the report, each with its reason.
    """

    status: AgentStatus
    report: ReportT | None = None
    error: AgentError | None = None
    suppressed: list[dict[str, Any]] = Field(default_factory=list)
