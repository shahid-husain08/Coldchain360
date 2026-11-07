import re
from typing import Optional, Tuple

# Official 2-digit Indian GST State / Union Territory Codes
VALID_GST_STATE_CODES = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "25": "Daman and Diu (Legacy)",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "28": "Andhra Pradesh (Legacy)",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
    "99": "Centre Jurisdiction",
}

GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")
IFSC_REGEX = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")

GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def compute_gstin_check_digit(prefix14: str) -> str:
    """
    Calculate the 15th checksum character of an Indian GSTIN using
    the official Luhn Modulo 36 algorithm.
    Positional multipliers: 1 for even index, 2 for odd index (0-indexed).
    """
    total = 0
    for i, ch in enumerate(prefix14):
        factor = 1 if i % 2 == 0 else 2
        prod = GSTIN_CHARS.index(ch) * factor
        total += (prod // 36) + (prod % 36)
    return GSTIN_CHARS[(36 - (total % 36)) % 36]


def mask_bank_account(account_num: Optional[str]) -> Optional[str]:
    """
    Mask a bank account number for operational/non-privileged roles.
    Preserves only the last 4 characters, replacing preceding characters with '•'.
    """
    if not account_num:
        return account_num
    cleaned = account_num.strip()
    if len(cleaned) <= 4:
        return "••••"
    return f"{'•' * (len(cleaned) - 4)}{cleaned[-4:]}"


class TaxValidationError(ValueError):
    """Raised when statutory tax identifiers (GSTIN, PAN, State Code) fail validation."""
    pass


def normalize_gstin(v: Optional[str]) -> Optional[str]:
    """
    Validate and normalize Indian GST Identification Number (GSTIN).
    Ensures 15-character uppercase alphanumeric structure, valid embedded state code,
    and official Luhn Modulo 36 check digit.
    Returns normalized uppercase GSTIN or raises TaxValidationError.
    """
    if v is None:
        return None
    cleaned = v.strip().upper()
    if not cleaned:
        return None

    if len(cleaned) != 15:
        raise TaxValidationError(f"GSTIN must be exactly 15 characters. Provided length: {len(cleaned)}")

    if not GSTIN_REGEX.match(cleaned):
        raise TaxValidationError(
            f"Invalid GSTIN format '{cleaned}'. Must match pattern 2-digit state code + 10-char PAN + entity code + 'Z' + check digit."
        )

    state_code = cleaned[:2]
    if state_code not in VALID_GST_STATE_CODES:
        raise TaxValidationError(f"Invalid State Code '{state_code}' in GSTIN '{cleaned}'.")

    expected_check = compute_gstin_check_digit(cleaned[:14])
    if cleaned[14] != expected_check:
        raise TaxValidationError(
            f"Invalid GSTIN check digit '{cleaned[14]}' in '{cleaned}'. Expected '{expected_check}' per Luhn Modulo 36."
        )

    return cleaned


def normalize_pan(v: Optional[str]) -> Optional[str]:
    """Validate and normalize Indian Permanent Account Number (PAN)."""
    if v is None:
        return None
    cleaned = v.strip().upper()
    if not cleaned:
        return None

    if len(cleaned) != 10 or not PAN_REGEX.match(cleaned):
        raise TaxValidationError(f"Invalid PAN format '{cleaned}'. Must be 10 characters (5 letters, 4 digits, 1 letter).")

    return cleaned


def normalize_state_code(v: Optional[str]) -> Optional[str]:
    """Validate and normalize 2-digit GST state code."""
    if v is None:
        return None
    cleaned = v.strip()
    if not cleaned:
        return None

    if len(cleaned) == 1 and cleaned.isdigit():
        cleaned = f"0{cleaned}"

    if cleaned not in VALID_GST_STATE_CODES:
        raise TaxValidationError(f"Invalid 2-digit GST State Code '{cleaned}'. Must be between 01 and 38, 97, or 99.")

    return cleaned


def normalize_ifsc(v: Optional[str]) -> Optional[str]:
    """Validate and normalize Indian Financial System Code (IFSC) for bank transfers."""
    if v is None:
        return None
    cleaned = v.strip().upper()
    if not cleaned:
        return None

    if len(cleaned) != 11 or not IFSC_REGEX.match(cleaned):
        raise TaxValidationError(f"Invalid IFSC code '{cleaned}'. Must be 11 alphanumeric characters with '0' as 5th character.")

    return cleaned


def derive_and_validate_tax_profile(
    gstin: Optional[str],
    pan: Optional[str],
    state_code: Optional[str],
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Validate cross-field consistency between GSTIN, PAN, and State Code.
    If GSTIN is present:
    - Derives PAN if PAN is omitted, or asserts that provided PAN matches characters 3-12 of GSTIN.
    - Derives State Code if State Code is omitted, or asserts that provided State Code matches characters 1-2 of GSTIN.
    If GSTIN is absent:
    - Validates standalone PAN and State Code independently (for legitimate unregistered customers).
    """
    norm_gstin = normalize_gstin(gstin)
    norm_pan = normalize_pan(pan)
    norm_state = normalize_state_code(state_code)

    if norm_gstin:
        gstin_state = norm_gstin[:2]
        gstin_pan = norm_gstin[2:12]

        if norm_state and norm_state != gstin_state:
            raise TaxValidationError(
                f"State code '{norm_state}' does not match GSTIN state prefix '{gstin_state}'."
            )
        norm_state = gstin_state

        if norm_pan and norm_pan != gstin_pan:
            raise TaxValidationError(
                f"PAN '{norm_pan}' does not match embedded PAN in GSTIN '{gstin_pan}'."
            )
        norm_pan = gstin_pan

    return norm_gstin, norm_pan, norm_state
