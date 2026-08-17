"""In-memory member records. Synthetic only — never real PII."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Member:
    member_id: str
    name: str
    savings_balance: str
    status: str = "active"


MEMBERS: dict[str, Member] = {
    "12345": Member("12345", "Alex Rivera", "$4,250.18", "active"),
    "67890": Member("67890", "Jordan Blake", "$890.50", "active"),
    "24680": Member("24680", "Sam Patel", "$12,004.00", "restricted"),
}

VALID_ID = frozenset({"12345", "67890", "24680"})
