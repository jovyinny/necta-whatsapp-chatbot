"""Reusable enums."""

from enum import StrEnum


class ExamType(StrEnum):
    """Supported Exam Types."""

    FTNA = "ftna"  # Form Two National Assessment
    CSEE = "csee"  # Certificate of Secondary Education Examination
    ACSEE = "acsee"  # Advanced Certificate of Secondary Education Examination
    PSLE = "psle"  # Primary School Leaving Examination (STD 7)
