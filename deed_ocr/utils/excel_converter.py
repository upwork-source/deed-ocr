import re
from fractions import Fraction
from pathlib import Path
from typing import Dict, Any, List, Sequence, Optional
from datetime import datetime
import json
import ast

import pandas as pd
import csv

# Import state abbreviation function from trs_validator
try:
    from deed_ocr.utils.trs_validator import TRSValidator, get_state_abbreviation_from_name as trs_get_state_abbr
    # Create a standalone function that doesn't require class initialization
    def get_state_abbreviation_from_name(state_name: str) -> Optional[str]:
        """Get state abbreviation from state name using TRS validator logic."""
        return trs_get_state_abbr(state_name)
except ImportError:
    # Fallback implementation if import fails
    def get_state_abbreviation_from_name(state_name: str) -> Optional[str]:
        """Fallback function to get state abbreviation from state name."""
        state_to_abbr = {
            "colorado": "CO",
            "wyoming": "WY",
            "nebraska": "NE", 
            "kansas": "KS",
            "new mexico": "NM",
            "utah": "UT",
            "oklahoma": "OK",
            "texas": "TX",
            "north dakota": "ND",
            "south dakota": "SD",
            "montana": "MT"
        }
        return state_to_abbr.get(state_name.lower()) if state_name else None

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def standardize_aliquot(aliquot_list):
    """
    Standardizes a list of aliquot strings by:
    - Replacing ½ and 1/2 and /2 with 2
    - Removing 1/4 and /4 suffixes
    - Removing spaces
    
    Args:
        aliquot_list: List of aliquot strings
    
    Returns:
        List of standardized aliquot strings
    
    Examples:
    ["W2NW1/4", "SE1/4NW1/4", "N2SW1/4", "SE1/4", "SW1/4NE1/4"] -> ["W2NW", "SENW", "N2SW", "SE", "SWNE"]
    ["S½"] -> ["S2"]
    ["E1/2NW1/4"] -> ["E2NW"]
    ["E/2NW/4"] -> ["E2NW"]
    ["E1/2 NW"] -> ["E2NW"]
    """
    standardized = []
    
    for aliquot_string in aliquot_list:
        # Replace fractions with 2
        aliquot = aliquot_string.replace('½', '2')
        aliquot = aliquot.replace('1/2', '2')
        aliquot = aliquot.replace('/2', '2')
        
        # Remove quarters (1/4 and /4)
        aliquot = aliquot.replace('1/4', '')
        aliquot = aliquot.replace('/4', '')
        aliquot = aliquot.replace('4', '')
        
        standardized.append(aliquot)
    
    return standardized


def standardize_trs_directions(trs_value: str) -> str:
    """
    Standardize TRS directions by converting full direction words to abbreviations.
    
    Args:
        trs_value: TRS value that may contain full direction words
        
    Returns:
        Standardized TRS value with single-letter directions
        
    Examples:
        "Township 7 North" -> "Township 7 N"
        "Range 58 West" -> "Range 58 W"
        "T7N R58W S14" -> "T7N R58W S14" (already standardized)
        "0070 NORTH" -> "0070 N"
        "0580 WEST" -> "0580 W"
    """
    if not trs_value or not isinstance(trs_value, str):
        return str(trs_value) if trs_value else ""
    
    # Replace full direction words with abbreviations
    standardized = trs_value
    
    # Handle variations with different spacing and case
    direction_replacements = [
        (' North', ' N'),
        (' NORTH', ' N'),
        (' South', ' S'),
        (' SOUTH', ' S'),
        (' East', ' E'),
        (' EAST', ' E'),
        (' West', ' W'),
        (' WEST', ' W'),
        # Handle cases where the direction word is at the end
        ('North', 'N'),
        ('NORTH', 'N'),
        ('South', 'S'),
        ('SOUTH', 'S'),
        ('East', 'E'),
        ('EAST', 'E'),
        ('West', 'W'),
        ('WEST', 'W'),
    ]
    
    for old, new in direction_replacements:
        standardized = standardized.replace(old, new)
    
    return standardized


def standardize_trs_details(trs_details: Dict[str, Any]) -> Dict[str, Any]:
    """
    Standardize TRS details by converting full direction words to abbreviations.
    
    Args:
        trs_details: Dictionary containing TRS details
        
    Returns:
        Standardized TRS details dictionary
    """
    if not isinstance(trs_details, dict):
        return trs_details
    
    standardized = dict(trs_details)
    
    # Standardize Township field
    if 'Township' in standardized and standardized['Township']:
        standardized['Township'] = standardize_trs_directions(str(standardized['Township']))
    
    # Standardize Range field
    if 'Range' in standardized and standardized['Range']:
        standardized['Range'] = standardize_trs_directions(str(standardized['Range']))
    
    # Standardize TRS field if present
    if 'TRS' in standardized and standardized['TRS']:
        standardized['TRS'] = standardize_trs_directions(str(standardized['TRS']))
    
    return standardized


def _extract_digits_and_orientation(value: str) -> tuple[str, str]:
    """Return (digits, orientation) from a Township / Range string.

    Examples:
    >>> _extract_digits_and_orientation('8N')
    ('8', 'N')
    >>> _extract_digits_and_orientation('56W')
    ('56', 'W')
    >>> _extract_digits_and_orientation('12')
    ('12', '')
    >>> _extract_digits_and_orientation('0070 NORTH')
    ('0070', 'N')
    >>> _extract_digits_and_orientation('0580 WEST')
    ('0580', 'W')
    """
    if not value:
        return "", ""
    value = value.strip()
    digits_match = re.match(r"(\d+)", value)
    digits = digits_match.group(1) if digits_match else ""
    orientation = value[len(digits):] if digits else value  # remainder
    if orientation:
        orientation = orientation.strip().upper()
        
        # Standardize full direction words to single letters
        direction_mapping = {
            "NORTH": "N",
            "SOUTH": "S", 
            "EAST": "E",
            "WEST": "W"
        }
        
        # Handle full words
        if orientation in direction_mapping:
            orientation = direction_mapping[orientation]
            
    return digits, orientation

def extract_first_number(text: str) -> str:
    """
    Extract the first number from a string and convert it to decimal.
    
    Args:
        text (str): Input string containing numbers
        
    Returns:
        str: Decimal representation of first number, or empty string if no number found
    """
    # Handle None or non-string inputs
    if text is None:
        text = ""
    elif not isinstance(text, str):
        text = str(text)
    
    # Pattern to match fractions (like 1/8, 12 1/2) or decimal numbers
    pattern = r'(\d+(?:\s+\d+\/\d+|\.\d+|\/\d+)|\d+)'
    
    match = re.search(pattern, text)
    
    if not match:
        return ""
    
    number_str = match.group(1).strip()
    
    try:
        # Handle mixed fractions (like "12 1/2")
        if ' ' in number_str and '/' in number_str:
            parts = number_str.split(' ')
            whole = int(parts[0])
            fraction_part = Fraction(parts[1])
            result = whole + fraction_part
        
        # Handle simple fractions (like "1/8")
        elif '/' in number_str:
            result = Fraction(number_str)
        
        # Handle decimal numbers
        else:
            result = float(number_str)
        
        return str(float(result))
    
    except (ValueError, ZeroDivisionError):
        return ""


def extract_integer_from_text(text: str) -> int:
    """
    Extract integer from text by removing commas and converting to int.
    
    Args:
        text (str): Input string containing numbers with possible commas
        
    Returns:
        int: Integer value, or 0 if no valid number found
    """
    # Handle None or non-string inputs
    if text is None:
        return 0
    elif not isinstance(text, str):
        text = str(text)
    
    # Remove commas and spaces
    cleaned_text = text.replace(',', '').replace(' ', '')
    
    # Extract first number
    match = re.search(r'(\d+)', cleaned_text)
    
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return 0
    
    return 0


def extract_number_as_string(text: str) -> str:
    """
    Extract number from text by removing commas and returning as string.
    
    Args:
        text (str): Input string containing numbers with possible commas
        
    Returns:
        str: Number as string without commas, or empty string if no valid number found
    """
    # Handle None or non-string inputs
    if text is None:
        return ""
    elif not isinstance(text, str):
        text = str(text)
    
    # Remove commas and spaces
    cleaned_text = text.replace(',', '').replace(' ', '')
    
    # Extract first number
    match = re.search(r'(\d+)', cleaned_text)
    
    if match:
        return match.group(1)
    
    return ""


def parse_mixed_list_format(value: Any) -> List[str]:
    """
    Parse a value that could be:
    1. A proper Python list: ["string1", "string2"]
    2. A JSON-serialized string with double quotes: "[\"string1\", \"string2\"]"
    3. A JSON-serialized string with single quotes: "['string1', 'string2']"
    4. A single string value: "string1"
    5. None or empty
    
    Returns a list of strings, or empty list if parsing fails.
    
    Args:
        value: The value to parse
        
    Returns:
        List of strings extracted from the value
    """
    if value is None:
        return []
    
    # If it's already a list, return it (convert items to strings)
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    
    # If it's not a string, convert to string and treat as single item
    if not isinstance(value, str):
        return [str(value)]
    
    # If it's an empty string, return empty list
    value = value.strip()
    if not value:
        return []
    
    # Check if it looks like a JSON array (starts with [ and ends with ])
    if value.startswith('[') and value.endswith(']'):
        try:
            # First try to parse as JSON (handles double quotes)
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed if item is not None]
        except json.JSONDecodeError:
            pass
        
        try:
            # Try to parse as Python literal (handles single quotes)
            parsed = ast.literal_eval(value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed if item is not None]
        except (ValueError, SyntaxError):
            pass
        
        # If both fail, try to manually clean up common quote issues
        try:
            # Replace single quotes with double quotes for JSON parsing
            # But be careful with apostrophes in the content
            cleaned_value = value
            
            # Simple heuristic: if it starts with [' and ends with '], likely a Python list
            if value.startswith("['") and value.endswith("']"):
                # Replace single quotes at list boundaries and between items
                cleaned_value = value.replace("['", '["').replace("']", '"]').replace("', '", '", "')
            
            parsed = json.loads(cleaned_value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed if item is not None]
        except json.JSONDecodeError:
            pass
    
    # If all parsing attempts fail, treat as single string
    return [value]


def clean_empty_lists(value):
    """
    Clean lists that are completely empty (all elements are empty/whitespace).
    Returns empty string for completely empty lists, preserves structure for lists with content.
    
    Args:
        value: Any value, but specifically handles lists
        
    Returns:
        Empty string if all elements are empty/whitespace, otherwise returns original list unchanged
    
    Examples:
        [''] -> ""
        ['','',''] -> ""
        ['','','CO'] -> ['','','CO'] (keeps original structure)
        ['John', '', 'Doe'] -> ['John', '', 'Doe'] (keeps original structure)
        [] -> ""
    """
    if isinstance(value, list):
        # Return empty string if list is empty
        if not value:
            return ""
            
        # Check if ALL elements are empty/whitespace
        if all(item is None or not str(item).strip() for item in value):
            return ""
        
        # Otherwise return the original list unchanged
        return value
    return value

def detect_oil(text: str) -> bool:
    """
    Detect 'oil' or 'oils' in text with various options.
    
    Args:
        text (str): Input string to check
        mode (str): Detection mode - 'oil', 'oils', 'any', or 'both'
        return_type (str): 'bool' for boolean result, 'type' for match type
        
    Returns:
        bool or str: Based on return_type parameter
    """
    # Handle None or non-string inputs
    if text is None:
        text = ""
    elif not isinstance(text, str):
        text = str(text)
    
    has_oil = bool(re.search(r'\boil\b', text, re.IGNORECASE))
    
    return has_oil

def _simplified_trs(township: str, rng: str, section: str) -> str:
    """Create simplified TRS string (e.g. T08N R56W S20).
    
    Format: T[township][orientation] R[range][orientation] S[section]
    Handle missing components gracefully.
    """
    parts = []
    
    # Handle Township
    if township:
        t_digits, t_ori = _extract_digits_and_orientation(township)
        if t_digits:
            # Pad single digits with leading zero
            if len(t_digits) == 1:
                t_digits = f"0{t_digits}"
            parts.append(f"T{t_digits}{t_ori}")
    
    # Handle Range
    if rng:
        r_digits, r_ori = _extract_digits_and_orientation(rng)
        if r_digits:
            # Pad single digits with leading zero
            if len(r_digits) == 1:
                r_digits = f"0{r_digits}"
            parts.append(f"R{r_digits}{r_ori}")
    
    # Handle Section
    if section:
        section_str = str(section).strip()
        if section_str:
            # Pad section to 2 digits
            section_digits = section_str.zfill(2)
            parts.append(f"S{section_digits}")
    
    return " ".join(parts)


def _format_date_mmdyyyy(date_str: str) -> str:
    """Format date string to MM/DD/YYYY format.
    
    Args:
        date_str: Date string in various formats
        
    Returns:
        Formatted date string (MM/DD/YYYY) or empty string if invalid
    """
    if not date_str or not isinstance(date_str, str):
        return ""
    
    date_str = date_str.strip()
    if not date_str:
        return ""
    
    # Common date patterns to try
    date_patterns = [
        r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})',  # MM/DD/YYYY or MM-DD-YYYY
        r'(\d{4})[/-](\d{1,2})[/-](\d{1,2})',  # YYYY/MM/DD or YYYY-MM-DD
        r'(\d{1,2})[/-](\d{1,2})[/-](\d{2})',  # MM/DD/YY or MM-DD-YY
        r'(\d{2})[/-](\d{2})[/-](\d{4})',      # DD/MM/YYYY or DD-MM-YYYY
    ]
    
    for pattern in date_patterns:
        match = re.search(pattern, date_str)
        if match:
            try:
                groups = match.groups()
                
                # Try different interpretations based on pattern
                if len(groups[2]) == 4:  # Full year
                    if int(groups[0]) > 12:  # First group > 12, likely DD/MM/YYYY
                        day, month, year = groups
                    else:  # Assume MM/DD/YYYY
                        month, day, year = groups
                elif len(groups[0]) == 4:  # YYYY-MM-DD format
                    year, month, day = groups
                else:  # Two-digit year
                    month, day, year_short = groups
                    # Convert 2-digit year to 4-digit (assume 20XX for years < 50, 19XX for >= 50)
                    year_int = int(year_short)
                    year = str(2000 + year_int if year_int < 50 else 1900 + year_int)
                
                # Validate ranges
                month_int = int(month)
                day_int = int(day)
                year_int = int(year)
                
                if 1 <= month_int <= 12 and 1 <= day_int <= 31 and 1900 <= year_int <= 2100:
                    # Validate the date
                    datetime(year_int, month_int, day_int)
                    return f"{month_int:02d}/{day_int:02d}/{year_int}"
                    
            except (ValueError, TypeError):
                continue
    
    return ""  # Return empty string if date cannot be parsed


def _multiply_pad(num_str: str) -> str:
    """Multiply the numeric value by 10 and pad to 4 digits (used for TRS_Row_Code)."""
    if not num_str:
        return ""
    try:
        num_val = int(num_str) * 10
    except ValueError:
        return ""
    return str(num_val).zfill(4)


def _trs_row_code(details: Dict[str, Any], township: str, rng: str, section: str, county: str) -> str:
    """Create the TRS_Row_Code with state abbreviation.
    
    Format: [STATE_ABBR]_[county]:[township_code]-[range_code]-[section_code]
    
    Returns empty string if Township or Range is missing/empty.
    """
    # Must have both Township and Range to create TRS_Row_Code
    if not township or not rng:
        return ""
    
    state = details.get("state", "")
    county = county
    
    # Get state abbreviation instead of full state name
    state_abbr = ""
    if state:
        state_abbr = get_state_abbreviation_from_name(state)
        if not state_abbr:
            state_abbr = state  # Fallback to original if abbreviation not found
    
    prefix = f"{state_abbr}_{county}:" if any([state_abbr, county]) else ""

    t_digits, t_ori = _extract_digits_and_orientation(township)
    r_digits, r_ori = _extract_digits_and_orientation(rng)

    t_code = f"{_multiply_pad(t_digits)}{t_ori}" if t_digits else ""
    r_code = f"{_multiply_pad(r_digits)}{r_ori}" if r_digits else ""
    s_code = str(section).zfill(3) if section else ""

    # Must have both township and range codes
    if not t_code or not r_code:
        return ""
    return f"{prefix}{t_code}-{r_code}-{s_code}"


def _generate_all_trs_row_codes(final_result: Dict[str, Any]) -> List[str]:
    """Generate all TRS_Row_Code values from the document's TRS_details.
    
    Args:
        final_result: The final result dictionary
        
    Returns:
        List of all unique TRS_Row_Code values in the document
    """
    details = final_result.get("details", {}) if isinstance(final_result.get("details"), dict) else {}
    
    # Get all TRS_details entries
    trs_details_list = final_result.get("TRS_details", [])
    if not isinstance(trs_details_list, list):
        trs_details_list = [trs_details_list] if trs_details_list else []
    
    # Filter valid entries and remove duplicates
    valid_trs_details = []
    seen_combinations = set()
    
    for trs_detail in trs_details_list:
        if isinstance(trs_detail, dict):
            township = trs_detail.get("Township", "")
            rng = trs_detail.get("Range", "")
            section = trs_detail.get("Section", "")
            county = trs_detail.get("County", "")
            
            # Only process if both Township and Range are present
            if not (township and str(township).strip() and rng and str(rng).strip()):
                continue
            
            # Handle null/None values properly for Section and County
            section_norm = str(section).strip() if section is not None else ""
            county_norm = str(county).strip() if county is not None else ""
            
            # Normalize for duplicate detection
            township_norm = str(township).lower().replace("north", "N").replace("south", "S").replace(" ", "").upper()
            rng_norm = str(rng).lower().replace("east", "E").replace("west", "W").replace(" ", "").upper()
            
            # Create unique key for this TRS combination
            trs_key = (township_norm, rng_norm, section_norm, county_norm)
            
            if trs_key not in seen_combinations:
                seen_combinations.add(trs_key)
                valid_trs_details.append({
                    "Township": township_norm,
                    "Range": rng_norm,
                    "Section": section_norm,
                    "County": county_norm
                })
    
    # Generate TRS codes from unique entries
    trs_codes = []
    for trs_detail in valid_trs_details:
        trs_code = _trs_row_code(details, trs_detail["Township"], trs_detail["Range"], 
                               trs_detail["Section"], trs_detail["County"])
        if trs_code:
            trs_codes.append(trs_code)
    
    return trs_codes


# ---------------------------------------------------------------------------
# Core conversion function
# ---------------------------------------------------------------------------

def _clean_circular_references(obj, seen=None, max_depth=10, current_depth=0):
    """
    Clean circular references from nested data structures to prevent recursion errors.
    
    Args:
        obj: Object to clean
        seen: Set of already seen object IDs
        max_depth: Maximum recursion depth allowed
        current_depth: Current recursion depth
        
    Returns:
        Cleaned object without circular references
    """
    if seen is None:
        seen = set()
    
    # Prevent infinite recursion
    if current_depth > max_depth:
        return f"<MAX_DEPTH_EXCEEDED_{current_depth}>"
    
    # Handle None, basic types
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    
    # Check for circular reference
    obj_id = id(obj)
    if obj_id in seen:
        return f"<CIRCULAR_REF_{type(obj).__name__}>"
    
    try:
        # For dictionaries
        if isinstance(obj, dict):
            seen.add(obj_id)
            cleaned = {}
            for key, value in obj.items():
                try:
                    cleaned[str(key)] = _clean_circular_references(value, seen.copy(), max_depth, current_depth + 1)
                except Exception as e:
                    cleaned[str(key)] = f"<ERROR_CLEANING_{str(e)[:50]}>"
            return cleaned
        
        # For lists and tuples
        elif isinstance(obj, (list, tuple)):
            seen.add(obj_id)
            cleaned = []
            for item in obj:
                try:
                    cleaned.append(_clean_circular_references(item, seen.copy(), max_depth, current_depth + 1))
                except Exception as e:
                    cleaned.append(f"<ERROR_CLEANING_{str(e)[:50]}>")
            return cleaned
        
        # For other objects, try to convert to string safely
        else:
            return str(obj)[:200]  # Limit string length
            
    except Exception as e:
        return f"<CLEAN_ERROR_{str(e)[:50]}>"


def convert_final_result_to_excel(
    final_result: Dict[str, Any],
    output_excel_path: Path,
    instruction_csv_path: Optional[Path] = None,
    column_order: Optional[Sequence[str]] = None,
    trs_code_complete_path: Optional[str] = None,
    trs_code_without_path: Optional[str] = None,
    counties_json_path: Optional[str] = None,
    enable_trs_validation: bool = True,
) -> None:
    """Convert a *cleaned* final_result dictionary into an Excel file.

    Parameters
    ----------
    final_result: dict
        The contents of final_result.json already loaded in memory.
    output_excel_path: Path
        Destination path where the .xlsx file will be written.
    instruction_csv_path: Path | None
        Optional path to instruction.csv – used only to obtain column order.
    column_order: list[str] | None
        Explicit column order. Overrides *instruction_csv_path* if provided.
    trs_code_complete_path: str | None
        Path to TRS_CODE_COMPLETE dictionary for TRS validation.
    trs_code_without_path: str | None
        Path to TRS_CODE_WITHOUT dictionary for TRS validation.
    counties_json_path: str | None
        Path to counties JSON file for state mapping.
    enable_trs_validation: bool
        Whether to enable TRS validation (default: True).
    """
    # Clean circular references to prevent recursion errors
    try:
        import logging
        logger = logging.getLogger(__name__)
        logger.debug("Cleaning circular references from final_result")
        final_result = _clean_circular_references(final_result)
        logger.debug("Successfully cleaned circular references")
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(f"Error cleaning circular references: {str(e)}. Proceeding with original data.")
    
    # Determine column order
    if column_order is not None:
        columns = list(column_order)
    elif instruction_csv_path and instruction_csv_path.exists():
        with instruction_csv_path.open(newline="", encoding="utf-8") as csvfile:
            reader = csv.reader(csvfile)
            next(reader, None)  # skip header
            columns = [row[0] for row in reader if row]
    else:
        # Fallback to hard-coded order
        columns = [
            "Township",
            "Range",
            "Section",
            "Aliquot",
            "Simplified TRS",
            "TRS_Row_Code",
            "TRS_Doc_Code_List",
            "All_TRS_from_Document",
            "Document_Type",
            "Recording_Date",
            "Document_Date",
            "Effective_Date",
            "Granting_Language",
            "Lease_Royalty",
            "Lease_Royalty_Amended",
            "Lease_Primary_Term",
            "Book",
            "Page",
            "Ordered_Adjudged_Decreed",
            "Gross_Acreage",
            "Gross_Acreage_Check",
            "Lease Secondary_Term",
            "Reception Number",
            "Grantors_interest_mentioned",
            "Interest fraction",
            "Reservation",
            "Subject_to",
            "County",
            "State",
            "Grantor",
            "Grantee",
            "Grantor_address",
            "Grantee_address",
        ]

    # ------------------------------------------------------------------
    # Handle Grantor and Grantee arrays
    # ------------------------------------------------------------------
    
    details = final_result.get("details", {}) if isinstance(final_result.get("details"), dict) else {}
    
    # Extract grantor and grantee arrays
    grantor_list = details.get("grantor", [])
    grantee_list = details.get("grantee", [])
    
    # Ensure they are lists
    if not isinstance(grantor_list, list):
        grantor_list = [grantor_list] if grantor_list else []
    if not isinstance(grantee_list, list):
        grantee_list = [grantee_list] if grantee_list else []
    
    # Extract names and addresses from grantor/grantee objects
    grantor_names = []
    grantor_addresses = []
    grantee_names = []
    grantee_addresses = []
    
    for grantor in grantor_list:
        if isinstance(grantor, dict):
            name = grantor.get("name", "")
            address = grantor.get("address", "")
            grantor_names.append(str(name) if name else "")
            grantor_addresses.append(str(address) if address else "")
        elif grantor:
            grantor_names.append(str(grantor))
            grantor_addresses.append("")
    
    for grantee in grantee_list:
        if isinstance(grantee, dict):
            name = grantee.get("name", "")
            address = grantee.get("address", "")
            grantee_names.append(str(name) if name else "")
            grantee_addresses.append(str(address) if address else "")
        elif grantee:
            grantee_names.append(str(grantee))
            grantee_addresses.append("")

    # ------------------------------------------------------------------
    # TRS Validation - Only populate TRS fields if validation passes
    # ------------------------------------------------------------------
    trs_validation_results = []
    trs_validator = None
    
    # Prepare rows – one row per valid TRS_details entry (at least one row)
    trs_details_list = final_result.get("TRS_details", [])
    if not isinstance(trs_details_list, list):
        trs_details_list = [trs_details_list]
    
    # Filter out TRS_details entries that don't have both Township and Range
    valid_trs_details = []
    for trs_detail in trs_details_list:
        if isinstance(trs_detail, dict):
            # Standardize TRS directions before processing
            standardized_trs_detail = standardize_trs_details(trs_detail)
            
            township = standardized_trs_detail.get("Township", "")
            rng = standardized_trs_detail.get("Range", "")
            # Only include if both Township and Range are present and non-empty
            if township and str(township).strip() and rng and str(rng).strip():
                valid_trs_details.append(standardized_trs_detail)
    
    # Remove duplicates based on Township, Range, Section, and County combination
    # Duplicates are entries with same Township AND Range AND Section AND County
    # (Section and County can be empty, but must match exactly for duplicate detection)
    unique_trs_details = []
    seen_combinations = set()
    
    for trs_detail in valid_trs_details:
        township = str(trs_detail.get("Township", "")).strip()
        rng = str(trs_detail.get("Range", "")).strip()
        
        # Handle null/None values properly for Section and County
        section_raw = trs_detail.get("Section")
        section = str(section_raw).strip() if section_raw is not None else ""
        
        county_raw = trs_detail.get("County")
        county = str(county_raw).strip() if county_raw is not None else ""
        
        # Normalize township and range for comparison
        township_norm = township.lower().replace("north", "N").replace("south", "S").replace(" ", "").upper()
        rng_norm = rng.lower().replace("east", "E").replace("west", "W").replace(" ", "").upper()
        
        # Create unique key for this TRS combination
        trs_key = (township_norm, rng_norm, section, county)
        
        if trs_key not in seen_combinations:
            seen_combinations.add(trs_key)
            unique_trs_details.append(trs_detail)
    
    # Log deduplication results if any duplicates were found
    original_count = len(valid_trs_details)
    unique_count = len(unique_trs_details)
    if original_count > unique_count:
        import logging
        logger = logging.getLogger(__name__)
        logger.info(f"Removed {original_count - unique_count} duplicate TRS entries. "
                   f"Processing {unique_count} unique TRS combinations.")
    
    # Now perform TRS validation on the unique TRS details
    if enable_trs_validation and unique_trs_details:
        try:
            # Pre-load TRS dictionaries if not already cached
            from deed_ocr.utils.trs_validator import preload_trs_dictionaries
            preload_trs_dictionaries(trs_code_complete_path, trs_code_without_path)
            
            # Initialize TRS validator (will use cached dictionaries)
            trs_validator = TRSValidator(trs_code_complete_path, trs_code_without_path, counties_json_path)
            
            # Extract document state from details
            document_state = None
            if "details" in final_result and isinstance(final_result["details"], dict):
                document_state = final_result["details"].get("state")
            
            # Validate each TRS entry
            trs_validation_results = trs_validator.validate_trs_list(unique_trs_details, document_state)
            import logging
            logger = logging.getLogger(__name__)
            valid_count = sum(1 for result in trs_validation_results if result.is_valid)
            logger.info(f"TRS validation completed: {valid_count}/{len(trs_validation_results)} valid entries")
            
            # Filter out invalid TRS entries - only keep valid ones
            validated_trs_details = []
            for i, trs_detail in enumerate(unique_trs_details):
                if i < len(trs_validation_results) and trs_validation_results[i].is_valid:
                    validated_trs_details.append(trs_detail)
            
            # Update the list to only include valid TRS entries
            unique_trs_details = validated_trs_details
            
            # Update validation results to only include valid ones
            trs_validation_results = [result for result in trs_validation_results if result.is_valid]
            
            logger.info(f"Filtered to {len(unique_trs_details)} valid TRS entries for Excel output")
            
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"TRS validation failed: {str(e)}. Proceeding without validation.")
            trs_validation_results = []
    
    # Use filtered list, or create empty row if no valid TRS entries
    trs_details_list = unique_trs_details if unique_trs_details else [{}]

    rows: List[Dict[str, Any]] = []

    # Shared values across all rows
    details = final_result.get("details", {}) if isinstance(final_result.get("details"), dict) else {}
    lease_details = details.get("lease_details", {}) if isinstance(details.get("lease_details"), dict) else {}
    deed_details = details.get("deed_details", {}) if isinstance(details.get("deed_details"), dict) else {}
    gross_acreage = details.get("gross_acreage", "")
    
    # Keep these fields as lists instead of joining with semicolons
    legal_description_block_val = parse_mixed_list_format(final_result.get("legal_description_block", []))
    legal_description_block_val = clean_empty_lists(legal_description_block_val)

    # Note: Aliquot will now be extracted per TRS_details entry, not from top-level
    # This section is kept for backward compatibility with non-TRS fields

    interest_fraction_val = parse_mixed_list_format(final_result.get("Interest_fraction", [])) if not detect_oil(details.get("document_type", "")) else []
    interest_fraction_val = clean_empty_lists(interest_fraction_val)

    # Generate TRS_Doc_Code_List as array of all VALID TRS_Row_Code values in the document
    # Since we've already filtered trs_details_list to only include valid entries,
    # we can generate TRS codes for all entries in the list
    trs_doc_code_list_val = []
    for trs_detail in trs_details_list:
        if isinstance(trs_detail, dict):
            township = trs_detail.get("Township", "")
            rng = trs_detail.get("Range", "")
            section = trs_detail.get("Section", "")
            county = trs_detail.get("County", "")
            
            # Clean up the values before generating TRS code
            if township:
                township = township.lower().replace("north", "N").replace("south", "S").replace(" ", "").upper()
            if rng:
                rng = rng.lower().replace("east", "E").replace("west", "W").replace(" ", "").upper()
            if not county and details:
                county = details.get("county", "")
            
            trs_code = _trs_row_code(details, township, rng, section, county)
            if trs_code:
                trs_doc_code_list_val.append(trs_code)
    
    trs_doc_code_list_val = clean_empty_lists(trs_doc_code_list_val)
    reservation_val = parse_mixed_list_format(final_result.get("reserve_retain", []))
    reservation_val = clean_empty_lists(reservation_val)
    
    # Handle granting_language as complete list for each row (not iterating)
    granting_language_val = parse_mixed_list_format(details.get("granting_language", []))
    granting_language_val = clean_empty_lists(granting_language_val)
    
    # Handle Ordered_Adjudged_Decreed as complete list for each row (not iterating)
    ordered_adjudged_val = parse_mixed_list_format(final_result.get("judgment_description", []))
    ordered_adjudged_val = clean_empty_lists(ordered_adjudged_val)
    
    # Handle Subject_to as iterating field (keep existing behavior)
    subject_to_val = parse_mixed_list_format(final_result.get("subject_to", []))
    subject_to_val = clean_empty_lists(subject_to_val)
    
    #if subject_to_val still empty, then use subject_to from deed_details
    # if not subject_to_val:
    #     subject_to_val = parse_mixed_list_format(deed_details.get("subject_to", []))
    #     subject_to_val = clean_empty_lists(subject_to_val)
    

    lease_term = lease_details.get("lease_primary_term", lease_details.get("lease_term", ""))

    # Ensure lease_term is a string before regex processing
    if lease_term is None:
        lease_term = ""

    if not isinstance(lease_term, str):
        lease_term = str(lease_term)

    # Extract the first integer found in the lease term
    if lease_term:
        lease_term_match = re.search(r"\d+", lease_term)
        lease_term_number = lease_term_match.group(0) if lease_term_match else ""
    else:
        lease_term_number = ""
    
    gross_acreage_val = lease_details.get("gross_acreage", "") if lease_details.get("gross_acreage") else gross_acreage
    if gross_acreage_val != "":
        gross_acreage_val = re.search(r'\d+', str(gross_acreage_val))
        if gross_acreage_val:
            gross_acreage_val = gross_acreage_val.group(0)
        else:
            gross_acreage_val = ""
    else:
        gross_acreage_val = ""

    # ------------------------------------------------------------------
    # Compute total rows – consider TRS rows and iterating field rows
    # ------------------------------------------------------------------
    num_trs_rows = len(trs_details_list)
    
    # Calculate max rows needed for iterating fields (excluding Aliquot which is now per-TRS)
    # Note: granting_language_val, ordered_adjudged_val, and interest_fraction_val are now complete lists per row
    import logging
    logger = logging.getLogger(__name__)
    logger.info(f"Creating Excel with {num_trs_rows} rows (one per valid TRS entry)")
    if enable_trs_validation:
        logger.info("TRS validation was enabled - only valid TRS entries will create rows")
    else:
        logger.info("TRS validation was disabled - all TRS entries with Township and Range will create rows")
    
    total_rows = max(num_trs_rows, 1)

    for row_index in range(total_rows):
        # ----------------------- TRS-specific fields -----------------------
        # Since we've already filtered trs_details_list to only include valid entries,
        # all entries in the list are valid TRS entries
        if row_index < num_trs_rows:
            trs = trs_details_list[row_index]
            
            township = trs.get("Township", "")
            rng = trs.get("Range", "")
            section = trs.get("Section", "")
            county = trs.get("County", "")
            
            # Get Aliquot from this specific TRS_details entry
            trs_aliquot_raw = trs.get("aliquot", "")
            if trs_aliquot_raw:
                # Parse the aliquot value (handle mixed formats)
                trs_aliquot_list = parse_mixed_list_format(trs_aliquot_raw)
                if trs_aliquot_list:
                    # Standardize the aliquot values
                    standardized_aliquots = standardize_aliquot(trs_aliquot_list)
                    trs_aliquot = ", ".join(standardized_aliquots) if standardized_aliquots else ""
                else:
                    trs_aliquot = ""
            else:
                trs_aliquot = ""
        else:
            township = rng = section = county = ""
            trs_aliquot = ""

        if township:
            township = township.lower().replace("north", "N").replace("south", "S").replace(" ", "").upper()
        if rng:
            rng = rng.lower().replace("east", "E").replace("west", "W").replace(" ", "").upper()

        # If no county in TRS details, use document-level county
        if not county and details:
            county = details.get("county", "")

        # Handle different field filling strategies
        
        row: Dict[str, Any] = {
            # TRS-specific (may be blank) - All entries are valid since we filtered out invalid ones
            "Township": township,
            "Range": rng,
            "Section": section,
            "Simplified TRS": _simplified_trs(township, rng, section),
            "TRS_Row_Code": _trs_row_code(details, township, rng, section, county),

            # TRS-SPECIFIC FIELDS - Aliquot now comes from each TRS_details entry
            "Aliquot": trs_aliquot,
            
            # LIST FIELDS - Fill each row with the same complete list
            "Granting_Language": granting_language_val,
            "Interest fraction": interest_fraction_val,
            "Ordered_Adjudged_Decreed": ordered_adjudged_val,

            "Reservation": reservation_val,
            "Subject_to": subject_to_val,
            
            # LIST FIELDS - Fill each row with the same complete list (only valid TRS codes)
            "TRS_Doc_Code_List": trs_doc_code_list_val,
            "All_TRS_from_Document": legal_description_block_val,
            
            # SHARED FIELDS - Fill all rows with the same value (for single values)
            "Document_Type": f'{details.get("document_type", "")}, {details.get("document_subtype", "")}',
            "Recording_Date": _format_date_mmdyyyy(details.get("recorded_date", "")),
            "Document_Date": _format_date_mmdyyyy(details.get("document_date", "")),
            "Effective_Date": _format_date_mmdyyyy(details.get("effective_date", "")),
            "Lease_Royalty": extract_first_number(lease_details.get("lease_royalty", "none")),
            "Lease_Royalty_Amended": extract_first_number(lease_details.get("lease_royalty", "none")),
            "Lease_Primary_Term": lease_term_number,
            "Book": extract_number_as_string(details.get("book_county", "")),
            "Page": extract_number_as_string(details.get("page_county", "")),
            "Gross_Acreage": lease_details.get("gross_acreage", "") if lease_details.get("gross_acreage") else gross_acreage,
            "Gross_Acreage_Check": True if lease_details.get("gross_acreage") else "None",
            "Lease Secondary_Term": lease_details.get("lease_secondary_lease_term", ""),
            "Reception Number": extract_number_as_string(details.get("reception_number", "")),
            "Grantors_interest_mentioned": deed_details.get("grantors_interest", ""),
            "County": details.get("county", ""),
            "State": details.get("state", ""),
        }

        # ----------------------- Grantor/Grantee columns (as arrays) -----------------------
        row["Grantor"] = clean_empty_lists(grantor_names) if grantor_names else []
        row["Grantee"] = clean_empty_lists(grantee_names) if grantee_names else []
        row["Grantor_address"] = clean_empty_lists(grantor_addresses) if grantor_addresses else []
        row["Grantee_address"] = clean_empty_lists(grantee_addresses) if grantee_addresses else []

        # Ensure order & include only requested columns
        ordered_row = {col: row.get(col, "") for col in columns}
        
        # Clean empty lists from all fields in the row
        for key, value in ordered_row.items():
            ordered_row[key] = clean_empty_lists(value)
        
        rows.append(ordered_row)

    # Create DataFrame & write
    df = pd.DataFrame(rows, columns=columns)
    output_excel_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(output_excel_path, index=False, engine="openpyxl")


def combine_excel_files_to_index(
    results_dir: Path,
    output_index_path: Path,
    instruction_csv_path: Optional[Path] = None
) -> None:
    """
    Combine all final_result.xlsx files from processed PDFs into a single Index_Output.xlsx.
    
    Args:
        results_dir: Directory containing PDF result folders
        output_index_path: Path for the combined Index_Output.xlsx
        instruction_csv_path: Optional path to instruction.csv for column order
    """
    import logging
    logger = logging.getLogger(__name__)
    
    # Find all final_result.xlsx files
    excel_files = list(results_dir.rglob("final_result.xlsx"))
    
    if not excel_files:
        logger.warning(f"No final_result.xlsx files found in {results_dir}")
        return
    
    logger.info(f"Found {len(excel_files)} Excel files to combine")
    
    # Read all Excel files and combine them
    all_dataframes = []
    
    for excel_file in excel_files:
        try:
            df = pd.read_excel(excel_file, engine="openpyxl")
            if not df.empty:
                # Add document name column to identify source
                document_name = excel_file.parent.name  # Get folder name (PDF name)
                df.insert(0, 'Document_Name', document_name)
                all_dataframes.append(df)
                logger.info(f"Added {len(df)} rows from {document_name}")
        except Exception as e:
            logger.error(f"Error reading {excel_file}: {str(e)}")
            continue
    
    if not all_dataframes:
        logger.error("No valid Excel files could be read")
        return
    
    # Combine all dataframes
    combined_df = pd.concat(all_dataframes, ignore_index=True, sort=False)
    
    # Ensure output directory exists
    output_index_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Save combined Excel file
    combined_df.to_excel(output_index_path, index=False, engine="openpyxl")
    
    logger.info(f"Combined {len(all_dataframes)} Excel files into {output_index_path}")
    logger.info(f"Total rows in combined file: {len(combined_df)}")


def collect_and_rename_text_files(
    results_dir: Path,
    doc_texts_dir: Path
) -> None:
    """
    Collect all full_text.txt files and rename them to {pdf_name}_{reception_number}.txt
    in the doc_texts subfolder.
    
    Args:
        results_dir: Directory containing PDF result folders
        doc_texts_dir: Directory to save renamed text files
    """
    import logging
    import json
    logger = logging.getLogger(__name__)
    
    # Create doc_texts directory
    doc_texts_dir.mkdir(parents=True, exist_ok=True)
    
    # Find all PDF result folders
    pdf_folders = [d for d in results_dir.iterdir() if d.is_dir()]
    
    collected_count = 0
    
    for pdf_folder in pdf_folders:
        full_text_file = pdf_folder / "full_text.txt"
        final_result_file = pdf_folder / "final_result.json"
        
        if not full_text_file.exists():
            logger.warning(f"No full_text.txt found in {pdf_folder.name}")
            continue
            
        # Get PDF name from folder name
        pdf_name = pdf_folder.name
        
        # Try to get reception number from final_result.json
        reception_number = None
        if final_result_file.exists():
            try:
                with open(final_result_file, 'r', encoding='utf-8') as f:
                    final_result = json.load(f)
                
                # Extract reception number from details
                details = final_result.get("details", {})
                if isinstance(details, dict):
                    reception_number = details.get("reception_number")
                    
            except Exception as e:
                logger.warning(f"Could not read final_result.json from {pdf_folder.name}: {str(e)}")
        
        # Create new filename
        if reception_number:
            new_filename = f"{pdf_name}_{reception_number}.txt"
        else:
            new_filename = f"{pdf_name}_no_reception.txt"
            logger.warning(f"No reception number found for {pdf_name}, using {new_filename}")
        
        # Copy and rename the file
        try:
            new_file_path = doc_texts_dir / new_filename
            
            # Read content and write to new location
            with open(full_text_file, 'r', encoding='utf-8') as source:
                content = source.read()
            
            with open(new_file_path, 'w', encoding='utf-8') as dest:
                dest.write(content)
            
            collected_count += 1
            logger.info(f"Copied {pdf_folder.name}/full_text.txt -> {new_filename}")
            
        except Exception as e:
            logger.error(f"Error copying text file from {pdf_folder.name}: {str(e)}")
    
    logger.info(f"Collected {collected_count} text files in {doc_texts_dir}") 