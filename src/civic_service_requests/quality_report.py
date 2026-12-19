from dataclasses import dataclass


@dataclass(frozen=True)
class QualityReport:
    """Counts only. A failure names a rule and how many rows broke it, never a row."""

    row_count: int
    failures: dict[str, int]
    null_rates: dict[str, float]
    new_statuses: list[str]
    rejected: int

    @property
    def passed(self) -> bool:
        return not self.failures
