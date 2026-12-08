from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

RANK = {"Clear": 0, "Approach": 1, "Stop": 2}


@dataclass(frozen=True)
class Compare:
    cases: int = 0
    match: int = 0
    less_restrictive: int = 0
    more_cautious: int = 0

    def __add__(self, o: Compare) -> Compare:
        return Compare(
            self.cases + o.cases,
            self.match + o.match,
            self.less_restrictive + o.less_restrictive,
            self.more_cautious + o.more_cautious,
        )

    def json(self) -> dict[str, int]:
        return {
            "cases": self.cases,
            "match": self.match,
            "less_restrictive": self.less_restrictive,
            "more_cautious": self.more_cautious,
        }


def compare(pairs: Iterable[tuple[str, str]]) -> Compare:
    out = Compare()
    for jmri, lcos in pairs:
        out += Compare(1, int(lcos == jmri), int(RANK[lcos] < RANK[jmri]), int(RANK[lcos] > RANK[jmri]))
    return out
