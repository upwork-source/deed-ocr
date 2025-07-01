"""TRS Validation utility for validating Township, Range, Section details against TRS dictionaries."""

import json
import logging
import os
import re
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from io import StringIO
import sys

import pandas as pd

logger = logging.getLogger(__name__)


# Global dictionary cache to avoid reloading TRS dictionaries
_TRS_DICT_CACHE = {
    'trs_code_complete': None,
    'trs_code_without': None,
    'complete_path': None,
    'without_path': None,
    'loaded': False
}


def _load_trs_dictionaries_once(trs_code_complete_path: Optional[str] = None, 
                               trs_code_without_path: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Load TRS dictionaries once and cache them globally.
    
    Args:
        trs_code_complete_path: Path to TRS_CODE_COMPLETE dictionary
        trs_code_without_path: Path to TRS_CODE_WITHOUT dictionary
        
    Returns:
        Tuple of (trs_code_complete, trs_code_without) dictionaries
    """
    global _TRS_DICT_CACHE
    
    # Use environment variables as defaults
    if trs_code_complete_path is None:
        trs_code_complete_path = os.getenv("TRS_CODE_COMPLETE")
    if trs_code_without_path is None:
        trs_code_without_path = os.getenv("TRS_CODE_WITHOUT")
    
    # Check if already loaded with same paths
    if (_TRS_DICT_CACHE['loaded'] and 
        _TRS_DICT_CACHE['complete_path'] == trs_code_complete_path and
        _TRS_DICT_CACHE['without_path'] == trs_code_without_path):
        logger.debug("Using cached TRS dictionaries")
        return _TRS_DICT_CACHE['trs_code_complete'], _TRS_DICT_CACHE['trs_code_without']
    
    # Load dictionaries
    trs_code_complete = {}
    trs_code_without = {}
    
    # Load TRS_CODE_COMPLETE
    if trs_code_complete_path and Path(trs_code_complete_path).exists():
        try:
            with open(trs_code_complete_path, 'r') as f:
                trs_code_complete = json.load(f)
            logger.info(f"Loaded {len(trs_code_complete)} entries from TRS_CODE_COMPLETE: {trs_code_complete_path}")
        except Exception as e:
            logger.error(f"Error loading TRS_CODE_COMPLETE: {str(e)}")
    else:
        logger.warning(f"TRS_CODE_COMPLETE file not found: {trs_code_complete_path}")
    
    # Load TRS_CODE_WITHOUT
    if trs_code_without_path and Path(trs_code_without_path).exists():
        try:
            with open(trs_code_without_path, 'r') as f:
                trs_code_without = json.load(f)
            logger.info(f"Loaded {len(trs_code_without)} entries from TRS_CODE_WITHOUT: {trs_code_without_path}")
        except Exception as e:
            logger.error(f"Error loading TRS_CODE_WITHOUT: {str(e)}")
    else:
        logger.warning(f"TRS_CODE_WITHOUT file not found: {trs_code_without_path}")
    
    # Cache the results
    _TRS_DICT_CACHE.update({
        'trs_code_complete': trs_code_complete,
        'trs_code_without': trs_code_without,
        'complete_path': trs_code_complete_path,
        'without_path': trs_code_without_path,
        'loaded': True
    })
    
    logger.info("TRS dictionaries loaded and cached successfully")
    return trs_code_complete, trs_code_without


# Import state abbreviation function
try:
    from deed_ocr.utils.state_abbreviation import name_to_abbreviation
    def get_state_abbreviation_from_name(state_name: str) -> Optional[str]:
        """Get state abbreviation from state name."""
        if not state_name:
            return None
        # Try direct lookup first
        abbr = name_to_abbreviation.get(state_name)
        if abbr:
            return abbr
        # Try case-insensitive lookup
        for name, abbr in name_to_abbreviation.items():
            if name.lower() == state_name.lower():
                return abbr
        return None
except ImportError:
    # Fallback implementation if import fails
    def get_state_abbreviation_from_name(state_name: str) -> Optional[str]:
        """Fallback function to get state abbreviation from state name."""
        state_to_abbr = {
            "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
            "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
            "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
            "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
            "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO",
            "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
            "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH",
            "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
            "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
            "virginia": "VA", "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY"
        }
        return state_to_abbr.get(state_name.lower()) if state_name else None


class TRSValidationResult:
    """Result of TRS validation."""
    
    def __init__(self, is_valid: bool, log_messages: List[str], error_message: str = "", plssid: str = "", 
                 matched_trs_data: Optional[Dict[str, Any]] = None, successful_trs_code: str = "", 
                 found_township_direction: str = "", found_range_direction: str = ""):
        self.is_valid = is_valid
        self.log_messages = log_messages
        self.error_message = error_message
        self.plssid = plssid
        self.matched_trs_data = matched_trs_data or {}
        self.successful_trs_code = successful_trs_code
        self.found_township_direction = found_township_direction
        self.found_range_direction = found_range_direction
    
    def __str__(self):
        return f"Valid: {self.is_valid}, Messages: {'; '.join(self.log_messages)}, PLSSID: {self.plssid}"
    
    def parse_directions_from_trs_code(self, trs_code: str) -> Tuple[str, str]:
        """
        Parse township and range directions from a successful TRS code.
        
        Args:
            trs_code: The successful TRS code (e.g., "CO_Adams:0080N-0560W-001")
            
        Returns:
            Tuple of (township_direction, range_direction)
        """
        if not trs_code:
            return "", ""
        
        try:
            # Remove prefix if present (e.g., "CO_Adams:")
            if ':' in trs_code:
                trs_part = trs_code.split(':', 1)[1]
            else:
                trs_part = trs_code
            
            # Split into township-range-section parts
            parts = trs_part.split('-')
            if len(parts) >= 2:
                township_part = parts[0]  # e.g., "0080N"
                range_part = parts[1]     # e.g., "0560W"
                
                # Extract direction from township (last character)
                township_direction = township_part[-1] if township_part and township_part[-1] in ['N', 'S'] else ""
                
                # Extract direction from range (last character)
                range_direction = range_part[-1] if range_part and range_part[-1] in ['E', 'W'] else ""
                
                return township_direction, range_direction
        
        except Exception as e:
            logger.warning(f"Failed to parse directions from TRS code '{trs_code}': {e}")
        
        return "", ""


class TRSValidator:
    """Validates TRS (Township, Range, Section) details against TRS dictionaries."""
    
    def __init__(self, trs_code_complete_path: Optional[str] = None, trs_code_without_path: Optional[str] = None, counties_json_path: Optional[str] = None):
        """
        Initialize TRS validator.
        
        Args:
            trs_code_complete_path: Path to TRS_CODE_COMPLETE dictionary JSON file
            trs_code_without_path: Path to TRS_CODE_WITHOUT dictionary JSON file  
            counties_json_path: Path to counties list JSON file for state mapping
        """
        self.trs_code_complete_path = trs_code_complete_path or os.getenv("TRS_CODE_COMPLETE")
        self.trs_code_without_path = trs_code_without_path or os.getenv("TRS_CODE_WITHOUT")
        self.counties_json_path = counties_json_path
        
        self.trs_code_complete = {}
        self.trs_code_without = {}
        self.counties_data = None
        self.is_initialized = False
        
        self._load_trs_dictionaries()
        if counties_json_path:
            self._load_counties_data()
    
    def _load_trs_dictionaries(self):
        """Load TRS dictionaries using cached loading function."""
        try:
            # Use the cached loading function
            print(f"Loading TRS dictionaries from {self.trs_code_complete_path} and {self.trs_code_without_path}")
            self.trs_code_complete, self.trs_code_without = _load_trs_dictionaries_once(
                self.trs_code_complete_path, 
                self.trs_code_without_path
            )
            
            # Mark as initialized if at least one dictionary is loaded
            if self.trs_code_complete or self.trs_code_without:
                self.is_initialized = True
                logger.debug("TRS validator initialized successfully using cached dictionaries")
            else:
                logger.error("No TRS dictionaries could be loaded. TRS validation will be disabled.")
                
        except Exception as e:
            logger.error(f"Error loading TRS dictionaries: {str(e)}")
            self.is_initialized = False
    
    def _load_counties_data(self):
        """Load counties data for state mapping."""
        try:
            if not Path(self.counties_json_path).exists():
                logger.warning(f"Counties JSON file not found: {self.counties_json_path}")
                return
                
            with open(self.counties_json_path, 'r') as f:
                self.counties_data = json.load(f)
            logger.info(f"Loaded {len(self.counties_data)} counties from {self.counties_json_path}")
            
        except Exception as e:
            logger.error(f"Error loading counties data: {str(e)}")
            self.counties_data = None
    
    def get_state_from_county(self, county_name: str) -> Optional[str]:
        """
        Get state abbreviation from county name.
        
        Args:
            county_name: County name (e.g., "Adams County")
            
        Returns:
            State abbreviation (e.g., "CO") or None if not found
        """
        if not self.counties_data:
            # Default mapping for common counties if counties data not available
            county_to_state = {
                "adams": "CO", "weld": "CO", "larimer": "CO", "boulder": "CO", "jefferson": "CO",
                "arapahoe": "CO", "douglas": "CO", "el paso": "CO", "pueblo": "CO", "mesa": "CO"
            }
            clean_county = county_name.replace(' County', '').lower()
            return county_to_state.get(clean_county)
        
        # Remove county suffix for comparison
        clean_county_name = county_name.replace(' County', '')
        
        for county_data in self.counties_data:
            if county_data.get('County', '').replace(' County', '').lower() == clean_county_name.lower():
                return county_data.get('Abbreviation')
        
        return None
    
    def _extract_digits_and_orientation(self, value: str) -> Tuple[str, str]:
        """
        Extract digits and orientation from a Township/Range string.
        
        Args:
            value: Township or Range string (e.g., "8N", "56W", "12", "0070 NORTH", "0580 WEST")
            
        Returns:
            Tuple of (digits, standardized_orientation)
        """
        if not value:
            return "", ""
            
        value = value.strip()
        digits_match = re.match(r"(\d+)", value)
        digits = digits_match.group(1) if digits_match else ""
        orientation = value[len(digits):] if digits else value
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
    
    def _multiply_pad(self, num_str: str) -> str:
        """Multiply the numeric value by 10 and pad to 4 digits."""
        if not num_str:
            return ""
        try:
            num_val = int(num_str) * 10
        except ValueError:
            return ""
        return str(num_val).zfill(4)
    
    def _create_trs_row_code_variants(self, details: Dict[str, Any], township: str, rng: str, section: str, county: str) -> List[str]:
        """
        Create multiple TRS_Row_Code variants to handle missing directions and state abbreviations.
        
        Args:
            details: Document details containing state info
            township: Township string
            rng: Range string  
            section: Section string
            county: County string
            
        Returns:
            List of TRS_Row_Code variants to try for validation
        """
        # Must have both Township and Range to create TRS_Row_Code
        if not township or not rng:
            return []
        
        state = details.get("state", "")
        
        # Get state abbreviation instead of full state name
        state_abbr = ""
        if state:
            # Check if state is already an abbreviation (2 characters, all uppercase)
            if len(state) == 2 and state.isupper():
                state_abbr = state
            else:
                state_abbr = get_state_abbreviation_from_name(state)
                if not state_abbr:
                    state_abbr = state  # Fallback to original if abbreviation not found
        
        # Clean county name (remove "County" suffix and extra spaces)
        clean_county = county.replace(' County', '').strip() if county else ""
        
        prefix = f"{state_abbr}_{clean_county}:" if any([state_abbr, clean_county]) else ""

        t_digits, t_ori = self._extract_digits_and_orientation(township)
        r_digits, r_ori = self._extract_digits_and_orientation(rng)

        # Handle missing directions - create variants
        township_variants = []
        if t_digits:
            if t_ori:
                # Has direction, use it
                township_variants.append(f"{self._multiply_pad(t_digits)}{t_ori}")
            else:
                # No direction, try both N and S
                township_variants.extend([
                    f"{self._multiply_pad(t_digits)}N",
                    f"{self._multiply_pad(t_digits)}S"
                ])
        
        range_variants = []
        if r_digits:
            if r_ori:
                # Has direction, use it
                range_variants.append(f"{self._multiply_pad(r_digits)}{r_ori}")
            else:
                # No direction, try both E and W
                range_variants.extend([
                    f"{self._multiply_pad(r_digits)}E",
                    f"{self._multiply_pad(r_digits)}W"
                ])
        
        # Generate all combinations
        trs_codes = []
        for t_code in township_variants:
            for r_code in range_variants:
                if section:
                    s_code = str(section).zfill(3)
                    trs_codes.append(f"{prefix}{t_code}-{r_code}-{s_code}")
                else:
                    # No section - remove trailing "-"
                    trs_codes.append(f"{prefix}{t_code}-{r_code}")
        
        return trs_codes
    
    def validate_trs(self, trs_details: Dict[str, Any], document_state: Optional[str] = None) -> TRSValidationResult:
        """
        Validate a single TRS details entry using TRS dictionaries.
        
        Args:
            trs_details: Dictionary containing Township, Range, Section, County
            document_state: Optional state name from document details (e.g., "Colorado")
            
        Returns:
            TRSValidationResult with validation status and log messages
        """
        log_messages = []
        
        try:
            if not self.is_initialized:
                return TRSValidationResult(
                    False, 
                    ["TRS Validator not initialized - no TRS dictionaries loaded"],
                    "Validator not initialized"
                )
            
            # Validate required fields
            county = trs_details.get('County', None)
            range_ = trs_details.get('Range', None)
            township = trs_details.get('Township', None)
            section = trs_details.get('Section', None)
            
            if not township:
                log_messages.append("Township not provided in TRS details.")
                return TRSValidationResult(False, log_messages, "Missing township")
            
            if not range_:
                log_messages.append("Range not provided in TRS details.")
                return TRSValidationResult(False, log_messages, "Missing range")
            
            # Handle multiple counties separated by commas
            counties = [c.strip() for c in county.split(',') if c.strip()] if county else [""]
            log_messages.append(f"Found {len(counties)} county/counties: {', '.join(counties) if counties != [''] else 'None'}")
            
            # Use document state in details if provided
            details = {"state": document_state} if document_state else {}
            
            # Try validation against each county
            successful_counties = []
            found_match_data = None
            successful_trs_code = ""
            
            for county_name in counties:
                # Clean county name (remove "County" suffix if present)
                clean_county_name = county_name.replace(' County', '').strip()
                log_messages.append(f"Trying validation with county: {clean_county_name}")
                
                # Create TRS_Row_Code variants for this county
                trs_code_variants = self._create_trs_row_code_variants(details, township, range_, section, clean_county_name)
                
                if not trs_code_variants:
                    log_messages.append(f"Could not create TRS code variants for county: {clean_county_name}")
                    continue
                
                log_messages.append(f"Generated {len(trs_code_variants)} TRS code variants to try")
                
                # Try each variant for validation
                found_valid = False
                for trs_code in trs_code_variants:
                    log_messages.append(f"Trying TRS code: {trs_code}")
                    
                    # Try TRS_CODE_COMPLETE first (with section)
                    if section and trs_code in self.trs_code_complete:
                        match_data = self.trs_code_complete[trs_code]
                        log_messages.append(f"Found exact match in TRS_CODE_COMPLETE for {clean_county_name} County")
                        log_messages.append(f"Matched data: {match_data}")
                        successful_counties.append(clean_county_name)
                        found_match_data = match_data
                        successful_trs_code = trs_code
                        found_valid = True
                        break
                    
                    # Try TRS_CODE_WITHOUT (without section)
                    trs_code_without_section = trs_code.rsplit('-', 1)[0] if '-' in trs_code else trs_code
                    if trs_code_without_section in self.trs_code_without:
                        match_data_list = self.trs_code_without[trs_code_without_section]
                        if isinstance(match_data_list, list) and match_data_list:
                            match_data = match_data_list[0]  # Use first match
                            log_messages.append(f"Found match in TRS_CODE_WITHOUT for {clean_county_name} County")
                            log_messages.append(f"Matched data: {match_data}")
                            
                            # If section was provided, validate it against the match data
                            if section:
                                # Check if any entry in the list matches the section
                                section_matches = [entry for entry in match_data_list 
                                                 if str(entry.get('Section', '')).zfill(2) == str(section).zfill(2)]
                                if section_matches:
                                    log_messages.append(f"Section {section} validated successfully")
                                    found_match_data = section_matches[0]
                                else:
                                    log_messages.append(f"Section {section} not found in available sections for this TRS")
                                    continue
                            else:
                                found_match_data = match_data
                            
                            successful_counties.append(clean_county_name)
                            successful_trs_code = trs_code_without_section
                            found_valid = True
                            break
                    
                if found_valid:
                    break  # Found valid match for this county, move on
                
                if not found_valid:
                    log_messages.append(f"No valid TRS match found for county: {clean_county_name}")
            
            # Summary of validation results
            if not successful_counties:
                log_messages.append(f"TRS validation failed for all counties: {', '.join(counties)}")
                return TRSValidationResult(False, log_messages, "No valid counties found")
            else:
                log_messages.append(f"TRS validation successful for: {', '.join(successful_counties)}")
                if len(successful_counties) < len(counties):
                    failed_counties = [c for c in counties if c.replace(' County', '').strip() not in successful_counties]
                    log_messages.append(f"TRS validation failed for: {', '.join(failed_counties)}")
                
                plssid = found_match_data.get('PLSSID', '') if found_match_data else ''
                
                # Parse directions from successful TRS code
                result = TRSValidationResult(True, log_messages, plssid=plssid, matched_trs_data=found_match_data, successful_trs_code=successful_trs_code)
                township_direction, range_direction = result.parse_directions_from_trs_code(successful_trs_code)
                result.found_township_direction = township_direction
                result.found_range_direction = range_direction
                
                # Log found directions if any were missing originally
                t_digits, t_ori = self._extract_digits_and_orientation(township)
                r_digits, r_ori = self._extract_digits_and_orientation(range_)
                
                if t_digits and not t_ori and township_direction:
                    log_messages.append(f"Found missing township direction: {township_direction}")
                if r_digits and not r_ori and range_direction:
                    log_messages.append(f"Found missing range direction: {range_direction}")
                
                return result
                
        except Exception as e:
            log_messages.append(f"Validation error: {str(e)}")
            return TRSValidationResult(False, log_messages, f"Validation error: {str(e)}")
    
    def validate_trs_list(self, trs_details_list: List[Dict[str, Any]], document_state: Optional[str] = None) -> List[TRSValidationResult]:
        """
        Validate a list of TRS details and update them with found directions.
        
        Args:
            trs_details_list: List of TRS details dictionaries
            document_state: Optional state name from document details (e.g., "Colorado")
            
        Returns:
            List of TRSValidationResult objects
        """
        results = []
        for i, trs_details in enumerate(trs_details_list):
            logger.info(f"Validating TRS {i+1}/{len(trs_details_list)}: {trs_details}")
            result = self.validate_trs(trs_details, document_state)
            
            # If validation was successful and we found missing directions, update the original TRS details
            if result.is_valid and (result.found_township_direction or result.found_range_direction):
                township = trs_details.get('Township', '')
                range_ = trs_details.get('Range', '')
                
                # Update township with found direction if it was missing
                if result.found_township_direction and township:
                    t_digits, t_ori = self._extract_digits_and_orientation(township)
                    if t_digits and not t_ori:
                        updated_township = f"{t_digits}{result.found_township_direction}"
                        trs_details['Township'] = updated_township
                        logger.info(f"Updated Township from '{township}' to '{updated_township}'")
                
                # Update range with found direction if it was missing
                if result.found_range_direction and range_:
                    r_digits, r_ori = self._extract_digits_and_orientation(range_)
                    if r_digits and not r_ori:
                        updated_range = f"{r_digits}{result.found_range_direction}"
                        trs_details['Range'] = updated_range
                        logger.info(f"Updated Range from '{range_}' to '{updated_range}'")
                
                # Update the TRS field if it exists
                if 'TRS' in trs_details:
                    township_str = trs_details.get('Township', '')
                    range_str = trs_details.get('Range', '')
                    section_str = trs_details.get('Section', '')
                    
                    # Reconstruct TRS string
                    trs_parts = []
                    if township_str:
                        trs_parts.append(f"T{township_str}")
                    if range_str:
                        trs_parts.append(f"R{range_str}")
                    if section_str:
                        trs_parts.append(f"S{section_str}")
                    
                    if trs_parts:
                        updated_trs = " ".join(trs_parts)
                        trs_details['TRS'] = updated_trs
                        logger.info(f"Updated TRS to '{updated_trs}'")
            
            results.append(result)
            
        return results


def create_trs_validation_excel(
    trs_details_list: List[Dict[str, Any]], 
    validation_results: List[TRSValidationResult],
    output_excel_path: Path,
    document_name: str = ""
) -> None:
    """
    Create Excel file with TRS validation results.
    
    Args:
        trs_details_list: List of TRS details dictionaries
        validation_results: List of corresponding validation results
        output_excel_path: Path to save Excel file
        document_name: Name of the document being validated
    """
    rows = []
    
    for i, (trs_details, validation_result) in enumerate(zip(trs_details_list, validation_results)):
        # Handle multiple counties in the display
        county_str = trs_details.get("County", "")
        
        # Determine validation status
        status = "Valid" if validation_result.is_valid else "Invalid"
        
        # Show found directions if any were discovered
        found_directions = ""
        if validation_result.found_township_direction or validation_result.found_range_direction:
            direction_parts = []
            if validation_result.found_township_direction:
                direction_parts.append(f"T:{validation_result.found_township_direction}")
            if validation_result.found_range_direction:
                direction_parts.append(f"R:{validation_result.found_range_direction}")
            found_directions = ", ".join(direction_parts)
        
        row = {
            "Document": document_name,
            "TRS_Index": i + 1,
            "Township": trs_details.get("Township", ""),
            "Range": trs_details.get("Range", ""),
            "Section": trs_details.get("Section", ""),
            "County": county_str,
            "TRS": trs_details.get("TRS", ""),
            "Found_Directions": found_directions,
            "is_valid_or_invalid": status,
            "log": "; ".join(validation_result.log_messages),
            "error_message": validation_result.error_message,
            "PLSSID": validation_result.plssid,
            "Successful_TRS_Code": validation_result.successful_trs_code
        }
        rows.append(row)
    
    # If no TRS details, create a row indicating no TRS found
    if not rows:
        rows.append({
            "Document": document_name,
            "TRS_Index": 0,
            "Township": "",
            "Range": "",
            "Section": "",
            "County": "",
            "TRS": "",
            "Found_Directions": "",
            "is_valid_or_invalid": "No TRS",
            "log": "No TRS details found in document",
            "error_message": "No TRS details extracted",
            "PLSSID": "",
            "Successful_TRS_Code": ""
        })
    
    # Create DataFrame and save to Excel
    df = pd.DataFrame(rows)
    
    # Ensure output directory exists
    output_excel_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Save to Excel
    df.to_excel(output_excel_path, index=False, engine="openpyxl")
    logger.info(f"TRS validation results saved to: {output_excel_path}")


def validate_trs_from_final_result(
    final_result_path: Path,
    trs_code_complete_path: Optional[str] = None,
    trs_code_without_path: Optional[str] = None,
    counties_json_path: Optional[str] = None,
    output_excel_path: Optional[Path] = None,
    update_final_result: bool = False
) -> List[TRSValidationResult]:
    """
    Validate TRS from a final_result.json file and optionally update it with found directions.
    
    Args:
        final_result_path: Path to final_result.json file
        trs_code_complete_path: Path to TRS_CODE_COMPLETE dictionary
        trs_code_without_path: Path to TRS_CODE_WITHOUT dictionary
        counties_json_path: Path to counties JSON file
        output_excel_path: Optional path to save Excel validation results
        update_final_result: Whether to update the final_result.json file with found directions
        
    Returns:
        List of TRSValidationResult objects
    """
    # Load final result
    with open(final_result_path, 'r', encoding='utf-8') as f:
        final_result = json.load(f)
    
    # Extract TRS details
    trs_details_list = final_result.get("TRS_details", [])
    if not isinstance(trs_details_list, list):
        trs_details_list = [trs_details_list] if trs_details_list else []
    
    # Make a copy to track original values for logging
    original_trs_details = [details.copy() for details in trs_details_list]
    
    # Extract document state from details
    document_state = None
    if "details" in final_result and isinstance(final_result["details"], dict):
        document_state = final_result["details"].get("state")
    
    # Initialize validator
    validator = TRSValidator(trs_code_complete_path, trs_code_without_path, counties_json_path)
    
    # Validate TRS with document state (this will update trs_details_list with found directions)
    validation_results = validator.validate_trs_list(trs_details_list, document_state)
    
    # Update final result file if requested and directions were found
    if update_final_result:
        # Check if any TRS details were updated
        updated = False
        for i, (original, current) in enumerate(zip(original_trs_details, trs_details_list)):
            if original != current:
                updated = True
                logger.info(f"TRS {i+1} updated from {original} to {current}")
        
        if updated:
            # Update the final result with the modified TRS details
            final_result["TRS_details"] = trs_details_list
            
            # Save the updated final result
            with open(final_result_path, 'w', encoding='utf-8') as f:
                json.dump(final_result, f, indent=2, ensure_ascii=False)
            logger.info(f"Updated final result file with found directions: {final_result_path}")
        else:
            logger.info("No TRS details were updated - final result file unchanged")
    
    # Create Excel if path provided
    if output_excel_path:
        document_name = final_result_path.parent.name
        create_trs_validation_excel(
            trs_details_list, 
            validation_results, 
            output_excel_path, 
            document_name
        )
    
    return validation_results


def preload_trs_dictionaries(trs_code_complete_path: Optional[str] = None, 
                            trs_code_without_path: Optional[str] = None) -> bool:
    """
    Pre-load TRS dictionaries to cache them for subsequent validations.
    
    Args:
        trs_code_complete_path: Path to TRS_CODE_COMPLETE dictionary
        trs_code_without_path: Path to TRS_CODE_WITHOUT dictionary
        
    Returns:
        True if at least one dictionary was loaded successfully, False otherwise
    """
    try:
        trs_complete, trs_without = _load_trs_dictionaries_once(
            trs_code_complete_path, 
            trs_code_without_path
        )
        return bool(trs_complete or trs_without)
    except Exception as e:
        logger.error(f"Error pre-loading TRS dictionaries: {str(e)}")
        return False


def clear_trs_cache() -> None:
    """
    Clear the TRS dictionary cache. Useful for testing or reloading dictionaries.
    """
    global _TRS_DICT_CACHE
    _TRS_DICT_CACHE.update({
        'trs_code_complete': None,
        'trs_code_without': None,
        'complete_path': None,
        'without_path': None,
        'loaded': False
    })
    logger.info("TRS dictionary cache cleared")


def get_trs_cache_info() -> Dict[str, Any]:
    """
    Get information about the current TRS dictionary cache.
    
    Returns:
        Dictionary with cache information
    """
    global _TRS_DICT_CACHE
    return {
        'loaded': _TRS_DICT_CACHE['loaded'],
        'complete_path': _TRS_DICT_CACHE['complete_path'],
        'without_path': _TRS_DICT_CACHE['without_path'],
        'complete_entries': len(_TRS_DICT_CACHE['trs_code_complete']) if _TRS_DICT_CACHE['trs_code_complete'] else 0,
        'without_entries': len(_TRS_DICT_CACHE['trs_code_without']) if _TRS_DICT_CACHE['trs_code_without'] else 0,
    }