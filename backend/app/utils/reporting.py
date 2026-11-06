"""Reporting utilities for ColdChain360 Phase 3D.

Provides:
1. Deterministic date boundary validation (UTC calendar days, inclusive 365-day cap).
2. Spreadsheet formula-injection protection and CSV cell formatting.
3. Lightweight pagination and ageing bucket helpers.
"""
import csv
import io
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple, TypeVar

from app.schemas.reports import ReportPageResponse, UnitQuantitySummary

T = TypeVar("T")

# Spreadsheet formula trigger characters that execute commands or formulas in Excel / Calc / Sheets
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")

# Regular expression to match genuine numeric strings (integers or decimals, signed or unsigned)
# e.g., "-150", "-150.00", "+50.5", "42"
_NUMERIC_REGEX = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


class DateRangeValidationError(ValueError):
    """Raised when date range parameters violate business or duration rules."""
    pass


class DateBoundaryResult:
    """Encapsulates resolved inclusive and exclusive UTC reporting boundaries."""

    def __init__(
        self,
        start_date: date,
        end_date: date,
        calendar_days: int,
        start_utc: datetime,
        end_utc_inclusive: datetime,
        end_utc_exclusive: datetime,
    ) -> None:
        self.start_date = start_date
        self.end_date = end_date
        self.calendar_days = calendar_days
        self.start_utc = start_utc
        self.end_utc_inclusive = end_utc_inclusive
        self.end_utc_exclusive = end_utc_exclusive

    def __repr__(self) -> str:
        return (
            f"<DateBoundaryResult {self.start_date} to {self.end_date} "
            f"({self.calendar_days} calendar days, UTC [{self.start_utc} - {self.end_utc_exclusive})>"
        )


def resolve_date_filter_boundaries(
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    default_days: int = 30,
    max_calendar_days: int = 365,
    reference_now: Optional[datetime] = None,
) -> DateBoundaryResult:
    """
    Resolve and validate reporting date boundaries in UTC.

    Rules:
    - If to_date is omitted, defaults to the current UTC date.
    - If from_date is omitted, defaults to (end_date - default_days + 1) days ago,
      ensuring exactly default_days calendar days are covered.
    - Validates from_date <= to_date.
    - Counts inclusive calendar days: (to_date - from_date).days + 1.
    - Enforces max_calendar_days (e.g., 365 calendar days).
    - Returns timezone-aware UTC datetime bounds:
      * start_utc: 00:00:00.000000 UTC on start_date
      * end_utc_inclusive: 23:59:59.999999 UTC on end_date
      * end_utc_exclusive: 00:00:00.000000 UTC on (end_date + 1 day)
    """
    now_utc = reference_now if reference_now is not None else datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    today_utc = now_utc.date()

    end_d = to_date if to_date is not None else today_utc
    if from_date is not None:
        start_d = from_date
    else:
        # Cover exactly default_days calendar days ending on end_d
        start_d = end_d - timedelta(days=max(default_days - 1, 0))

    if start_d > end_d:
        raise DateRangeValidationError(
            f"from_date ({start_d}) cannot be after to_date ({end_d})."
        )

    # Inclusive calendar days count both start and end days
    calendar_days = (end_d - start_d).days + 1
    if calendar_days > max_calendar_days:
        raise DateRangeValidationError(
            f"Date range exceeds maximum allowed window of {max_calendar_days} calendar days. "
            f"Requested: {calendar_days} calendar days ({start_d} to {end_d})."
        )

    start_utc = datetime.combine(start_d, time.min).replace(tzinfo=timezone.utc)
    end_utc_inclusive = datetime.combine(end_d, time.max).replace(tzinfo=timezone.utc)
    end_utc_exclusive = datetime.combine(end_d + timedelta(days=1), time.min).replace(tzinfo=timezone.utc)

    return DateBoundaryResult(
        start_date=start_d,
        end_date=end_d,
        calendar_days=calendar_days,
        start_utc=start_utc,
        end_utc_inclusive=end_utc_inclusive,
        end_utc_exclusive=end_utc_exclusive,
    )


# ============================================================================
# CSV Formatting & Spreadsheet Formula Injection Protection
# ============================================================================

def is_pure_number(s: str) -> bool:
    """Return True if s represents a standard numeric literal without formula triggers."""
    return bool(_NUMERIC_REGEX.match(s.strip()))


def _find_effective_trigger_content(val: str) -> str:
    """
    Find the first semantic content of val by stripping leading Unicode whitespace
    (c.isspace() == True, covering category Zs, Zl, Zp, and ASCII whitespace)
    as well as leading invisible formatting characters (Unicode category 'Cf')
    and control characters (Unicode category 'Cc').
    """
    i = 0
    val_len = len(val)
    while i < val_len:
        c = val[i]
        if c.isspace() or unicodedata.category(c) in ("Cf", "Cc"):
            i += 1
        else:
            break
    return val[i:]


def sanitize_csv_text(val: str) -> str:
    """
    Protect untrusted text against spreadsheet formula injection (CVE-grade vulnerability).

    Spreadsheet engines (Excel, LibreOffice, Google Sheets) evaluate cells that begin
    with '=', '+', '-', '@', '\\t', or '\\r', even if preceded by whitespace or control characters.

    CRITICAL SECURITY & HARDENING RULES:
    1. Do NOT call .strip() on the original string prior to checking triggers;
       leading whitespace must not be discarded or used to bypass trigger detection.
    2. Check the first non-whitespace, non-control, non-formatting character for dangerous prefixes.
       - Python's .lstrip() strips all Unicode whitespace (category Zs, e.g. \\u00A0 NBSP, \\u2003 Em Space, \\u3000 Ideographic Space).
       - Invisible format characters (category Cf, e.g. \\u200B Zero-Width Space, \\uFEFF Zero-Width No-Break Space / BOM)
         are not stripped by .lstrip() alone. They are stripped during semantic inspection so an attacker cannot hide
         a formula trigger behind zero-width characters (e.g. '\\u200B=cmd' or '\\uFEFF@SUM(A1)').
    3. If a dangerous prefix is found, escape by prepending a single quote (').
    4. Genuine numeric strings (e.g. "-150.00", "+42.5", "42") are preserved as numbers without unnecessary
       single-quote escaping, provided they are not prefixed with control characters (\\t, \\r) or invisible format characters.
    5. Ordinary Unicode text (e.g. accented Latin, Asian, Indic scripts) remains completely untouched.
    """
    if not val:
        return ""

    effective = _find_effective_trigger_content(val)
    leading_prefix = val[: len(val) - len(effective)] if effective else val
    has_leading_control = any(c in ("\t", "\r") for c in leading_prefix)

    if not effective:
        # String contains only whitespace or invisible format/control characters
        if has_leading_control:
            return f"'{val}"
        return val

    first_char = effective[0]

    if has_leading_control or first_char in ("=", "+", "-", "@"):
        # Check if this is a genuine signed number (e.g. "-150.00" or "+42.5")
        if first_char in ("+", "-") and is_pure_number(effective) and not has_leading_control:
            # Preserve numeric representation only when leading prefix consists purely of legitimate whitespace
            # (i.e. val.lstrip() == effective). If invisible format characters (e.g. \\u200B) precede the sign,
            # it is suspicious and escaped as text.
            if val.lstrip() == effective:
                return val

        # Dangerous formula trigger detected -> prefix with single quote to force text evaluation
        return f"'{val}"

    return val


def format_csv_cell(val: Any) -> str:
    """
    Format a single Python object for safe CSV cell serialization.

    Formatting rules:
    - None -> empty cell ("")
    - Decimal -> two decimal places ("150.00", "-150.00"), preserving negative sign without quotes
    - int -> integer string ("42", "-42")
    - float -> two decimal places ("42.50", "-42.50")
    - bool -> "true" / "false"
    - date -> ISO format ("YYYY-MM-DD")
    - datetime -> ISO UTC string ("YYYY-MM-DD HH:MM:SS UTC")
    - Enum -> enum value string
    - Sequence (list/tuple) -> semicolon-separated string
    - str -> sanitized against spreadsheet formula injection
    """
    if val is None:
        return ""

    if isinstance(val, Decimal):
        # Native Decimal quantization to two decimal places
        return f"{val.quantize(Decimal('0.01')):.2f}"

    if isinstance(val, bool):
        return "true" if val else "false"

    if isinstance(val, int):
        return str(val)

    if isinstance(val, float):
        return f"{val:.2f}"

    if isinstance(val, datetime):
        if val.tzinfo is None:
            val = val.replace(tzinfo=timezone.utc)
        else:
            val = val.astimezone(timezone.utc)
        return val.strftime("%Y-%m-%d %H:%M:%S UTC")

    if isinstance(val, date):
        return val.isoformat()

    if isinstance(val, Enum):
        return sanitize_csv_text(str(val.value))

    if isinstance(val, (list, tuple, set)):
        formatted_items = [format_csv_cell(item) for item in val if item is not None]
        combined = "; ".join(formatted_items)
        return sanitize_csv_text(combined)

    # Any other type treated as string
    return sanitize_csv_text(str(val))


def format_csv_row(row: Sequence[Any]) -> List[str]:
    """Format a sequence of cell values into safe CSV string tokens."""
    return [format_csv_cell(cell) for cell in row]


def serialize_csv_rows(rows: Sequence[Sequence[Any]]) -> str:
    """
    Serialize multiple rows into an RFC-4180 compliant CSV string buffer.
    Uses standard csv.writer for compliant quoting of commas, double quotes, and newlines.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    for row in rows:
        writer.writerow(format_csv_row(row))
    return buffer.getvalue()


def generate_export_filename(report_name: str, reference_now: Optional[datetime] = None) -> str:
    """
    Generate a deterministic, safe Content-Disposition CSV export filename.
    Format: <clean_report_name>_<YYYYMMDD_HHMMSS>Z.csv
    """
    now = reference_now if reference_now is not None else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    clean_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", report_name.strip().lower())
    ts = now.strftime("%Y%m%d_%H%M%SZ")
    return f"{clean_name}_{ts}.csv"


# ============================================================================
# Pagination & Ageing Utilities
# ============================================================================

def validate_pagination(
    limit: int = 50,
    offset: int = 0,
    default_limit: int = 50,
    max_limit: int = 100,
) -> Tuple[int, int]:
    """Validate and clamp pagination parameters to prevent out-of-bounds queries."""
    clean_limit = limit if (1 <= limit <= max_limit) else default_limit
    clean_offset = offset if offset >= 0 else 0
    return clean_limit, clean_offset


def build_report_page(
    items: List[T],
    total: int,
    limit: int,
    offset: int,
    unit_summaries: Optional[List[UnitQuantitySummary]] = None,
    extra_summary: Optional[Dict[str, Any]] = None,
) -> ReportPageResponse[T]:
    """Assemble a standard paginated response envelope."""
    return ReportPageResponse[T](
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        unit_summaries=unit_summaries,
        extra_summary=extra_summary,
    )


def calculate_ageing_bracket(days: int) -> str:
    """
    Classify elapsed days in storage into standard ColdChain360 ageing brackets:
    - 0-30 Days: Fresh receipt
    - 31-60 Days: Standard storage
    - 61-90 Days: Maturing lot
    - 91-180 Days: Extended storage (priority dispatch candidate)
    - >180 Days: Critical ageing (inspection required)
    """
    if days <= 30:
        return "0-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    if days <= 180:
        return "91-180"
    return ">180"
