from __future__ import annotations

import re

from .models import ContentKind

METRIC_RE = re.compile(
    r"(?:"
    r"\d+(?:[.,]\d+)?\s*km"
    r"|\bHF\b"
    r"|\d{1,2}:\d{2}"
    r"|\d+\s*[x×]\s*\d+\s*m"
    r"|\b\d+\s*W\b"
    r"|\bRad\b"
    r"|\bErgometer\b"
    r"|\bAquajogging\b"
    r"|\b\d+\s*h\b"
    r")",
    re.IGNORECASE,
)

STATUS_RE = re.compile(
    r"(?:"
    r"\bkein\s+training\b"
    r"|\bkeine\s+training\b"
    r"|\bruhetag\b"
    r"|\bkrank\b"
    r"|\bregeneration\b"
    r"|\bpause\b"
    r"|\banreise\b"
    r"|\brückreise\b"
    r"|\burlaub\b"
    r"|\bzugfahrt\b"
    r"|\bsauna\w*\b"
    r"|^\s*frei\s*$"
    r")",
    re.IGNORECASE,
)

ALTERNATIVE_RE = re.compile(
    r"^\s*(?:"
    r"wenn\b"
    r"|falls\b"
    r"|je\s+nachdem\b"
    r"|oder\b"
    r"|kann\s+auch\b"
    r"|\(kann\s+auch\b"
    r"|alternativ\b"
    r")",
    re.IGNORECASE,
)

NOTE_RE = re.compile(
    r"(?:"
    r"^\s*semi\s*\?\s*$"
    r"|"
    r"\bgym\b"
    r"|\bstabi\b"
    r"|\bkraft\b"
    r"|\bfußstabi\b"
    r"|\bfussstabi\b"
    r"|\btreppe\b"
    r"|\bkoordination\b"
    r"|\bwir\s+treffen\b"
    r"|\btreffpunkt\b"
    r"|\bfeiertag\b"
    r"|\bweihnacht\w*\b"
    r"|\bpfingst\w*\b"
    r"|\bgruppentraining\b"
    r"|\brutsch\b"
    r"|\bgenießt\b"
    r"|\bhinweis\b"
    r"|\bbitte\b"
    r"|\bnotiz\b"
    r"|\birgendwo\b"
    r"|\bgemacht\s+werden\b"
    r"|^\s*\+\s*(?:AL|Gym|Stabi)\b"
    r")",
    re.IGNORECASE,
)


def classify_cell(value: str | None) -> tuple[ContentKind, list[str]]:
    if value is None:
        return ContentKind.EMPTY, []

    text = str(value).strip()
    if not text or text in {"-", "–", "—"}:
        return ContentKind.EMPTY, []
    flags: list[str] = []

    if ALTERNATIVE_RE.search(text):
        flags.append("alternative")
        return ContentKind.ALTERNATIVE, flags

    if STATUS_RE.search(text):
        flags.append("status")
        return ContentKind.RESULT, flags

    if METRIC_RE.search(text):
        flags.append("metric")
        return ContentKind.RESULT, flags

    if NOTE_RE.search(text):
        flags.append("hint")
        return ContentKind.NOTE, flags

    return ContentKind.UNKNOWN, []
