import re

DEFAULT_SHEET = "Tabelle1"

COL_DATE = 1
COL_WEEKDAY = 2
COL_PLAN = 3
COL_RESULT = 4

WEEK_HEADER_RE = re.compile(r"^\s*(\d{1,2})\.\s*KW\.?\s*$", re.IGNORECASE)
BRANCH_DECISION_RE = re.compile(
    r"(?:"
    r"wenn\s+(?:kein\s+)?wettkampf"
    r"|falls\s+(?:kein\s+)?wettkampf"
    r"|je\s+nachdem"
    r"|wettkampf\s+oder"
    r"|oder\s+wettkampf"
    r"|alternativ\s+(?:wettkampf|zu)"
    r"|wenn\s+(?!kein\b|ohne\b|wettkampf\b|race\b)[\w.-]+"
    r")",
    re.IGNORECASE,
)
