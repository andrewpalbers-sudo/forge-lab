"""Mechanical grader for Morning Brief text: counts what a self-check line can't be trusted to count."""
from .grade import CheckResult, Report, grade

__all__ = ["CheckResult", "Report", "grade"]
