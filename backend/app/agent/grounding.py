"""Grounding checks: every number and citation in model text must trace to tool output.

Grok never produces a number (CLAUDE.md rule 1). This module verifies that rule
after the fact: it extracts the numbers from a draft and checks each one against
the numbers in the tool outputs of the same run. Anything unmatched is reported,
never silently accepted.

Matching rules (deliberately strict):
  - plain numbers ("171", "3,904,000", "2011") must equal a tool number exactly;
  - scaled money ("$3.90M", "$4.4 million", "$205K") must equal a tool number
    rounded to the precision written;
  - percentages ("76%") must equal a tool number, or a tool ratio x 100, at the
    precision written;
  - identifiers (BPS-124, WO-S-016731, ev-...) and ISO dates are not numbers;
    dates are checked as literal substrings of tool output.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

from pydantic import BaseModel

_ID_RE = re.compile(r"\b(?:BPS|WO-S|WO)-\d+\b|\bev-[\w\-./]+|\bpc-[0-9a-f]+\b|\bovr-[\w\-]+", re.I)
_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_NUM_RE = re.compile(
    r"(?P<cur>\$)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s?(?P<suf>million|billion|thousand|[MBK](?![a-z])|%)?",
    re.I,
)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}
_CITE_RE = re.compile(r"\[([^\[\]]+)\]")


class NumberMention(BaseModel):
    text: str
    value: float          # as written, before scaling
    scale: float = 1.0    # multiplier from the suffix
    decimals: int = 0     # precision written
    percent: bool = False


class GroundingReport(BaseModel):
    numbers_checked: int
    ungrounded_numbers: list[str]
    dates_checked: int
    ungrounded_dates: list[str]
    citations: list[str]
    unknown_citations: list[str]
    grounded: bool


def extract_numbers(text: str) -> list[NumberMention]:
    clean = _DATE_RE.sub(" ", _ID_RE.sub(" ", text or ""))
    out: list[NumberMention] = []
    for m in _NUM_RE.finditer(clean):
        raw = m.group("num")
        start = m.start("num")
        # skip digits glued to letters (e.g. "p3", "grok4") — not quantities
        if start > 0 and clean[start - 1].isalpha():
            continue
        suf = (m.group("suf") or "").lower()
        num = raw.replace(",", "")
        decimals = len(num.split(".")[1]) if "." in num else 0
        out.append(NumberMention(
            text=m.group(0).strip(),
            value=float(num),
            scale=_SCALE.get(suf, 1.0),
            decimals=decimals,
            percent=suf == "%",
        ))
    return out


def _walk(obj: Any, nums: set[float], texts: list[str]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        nums.add(float(obj))
    elif isinstance(obj, str):
        texts.append(obj)
        for n in extract_numbers(obj):
            nums.add(n.value * n.scale)
            nums.add(n.value)
    elif isinstance(obj, dict):
        for v in obj.values():
            _walk(v, nums, texts)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _walk(v, nums, texts)


def tool_facts(outputs: Iterable[Any]) -> tuple[set[float], str]:
    """All numbers in the tool outputs, plus their text (for date checks)."""
    nums: set[float] = set()
    texts: list[str] = []
    for o in outputs:
        if isinstance(o, str):
            try:
                o = json.loads(o)
            except ValueError:
                pass
        _walk(o, nums, texts)
    return nums, "\n".join(texts)


def _matches(m: NumberMention, nums: set[float]) -> bool:
    tol = 0.5 * 10 ** (-m.decimals) + 1e-9
    if m.percent:
        return any(abs(x - m.value) <= tol or abs(x * 100 - m.value) <= tol for x in nums)
    if m.scale != 1.0:
        return any(abs(x / m.scale - m.value) <= tol for x in nums)
    if m.decimals:
        return any(abs(x - m.value) <= tol for x in nums)
    return m.value in nums


def check(text: str, outputs: Iterable[Any], *, known_ids: Iterable[str] = (),
          allowed_numbers: Iterable[float] = ()) -> GroundingReport:
    """Check `text` against tool `outputs`. `known_ids` are citable evidence/record ids."""
    nums, corpus = tool_facts(outputs)
    nums |= {float(x) for x in allowed_numbers}
    mentions = extract_numbers(text)
    ungrounded = [m.text for m in mentions if not _matches(m, nums)]
    dates = _DATE_RE.findall(text or "")
    bad_dates = [d for d in dates if d not in corpus]
    ids = set(known_ids)
    cites: list[str] = []
    for group in _CITE_RE.findall(text or ""):
        for c in re.split(r"[,;]\s*", group):
            c = c.strip()
            if c.startswith(("ev-", "pc-", "ovr-", "calc-", "WO-")):
                cites.append(c)
    unknown = [c for c in cites if c not in ids]
    return GroundingReport(
        numbers_checked=len(mentions),
        ungrounded_numbers=ungrounded,
        dates_checked=len(dates),
        ungrounded_dates=bad_dates,
        citations=cites,
        unknown_citations=unknown,
        grounded=not ungrounded and not bad_dates and not unknown,
    )
