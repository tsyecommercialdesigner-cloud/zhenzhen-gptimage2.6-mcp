"""Only proven rejection or non-delivery permits leaving unknown."""

from .contracts import SubmissionReceipt


def unknown(provider: str) -> SubmissionReceipt:
    return SubmissionReceipt("unknown", provider, error="SUBMISSION_UNKNOWN")


def rejected(provider: str, code: str = "PROVIDER_REJECTED") -> SubmissionReceipt:
    return SubmissionReceipt("rejected", provider, error=code)
