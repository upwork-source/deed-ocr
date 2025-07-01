#!/usr/bin/env python3
"""
Test script to demonstrate TRS direction filling functionality.
This script shows how the TRS validator can find and fill missing directions
when validating TRS details without directions.
"""

import os
import json
from pathlib import Path
from typing import Dict, Any, List

# Add the project root to the path
import sys
sys.path.insert(0, str(Path(__file__).parent / "deed_ocr"))

from deed_ocr.utils.trs_validator import TRSValidator, TRSValidationResult


def test_direction_filling():
    """Test TRS direction filling with sample data."""
    print("Testing TRS Direction Filling Functionality")
    print("=" * 50)
    
    # Sample TRS details without directions
    test_trs_details = [
        {
            "Township": "8",    # Missing direction
            "Range": "56",      # Missing direction
            "Section": "1",
            "County": "Adams",
            "TRS": "T8 R56 S1"
        },
        {
            "Township": "12N",  # Has direction
            "Range": "65",      # Missing direction
            "Section": "15",
            "County": "Weld",
            "TRS": "T12N R65 S15"
        },
        {
            "Township": "5",    # Missing direction
            "Range": "67W",     # Has direction
            "Section": "20",
            "County": "Boulder",
            "TRS": "T5 R67W S20"
        }
    ]
    
    print("Original TRS Details:")
    for i, trs in enumerate(test_trs_details, 1):
        print(f"  {i}. Township: {trs['Township']}, Range: {trs['Range']}, Section: {trs['Section']}, County: {trs['County']}")
    print()
    
    # Use environment variables if available, otherwise use placeholder paths
    trs_code_complete_path = os.getenv("TRS_CODE_COMPLETE", "/path/to/trs_code_complete.json")
    trs_code_without_path = os.getenv("TRS_CODE_WITHOUT", "/path/to/trs_code_without.json")
    
    print(f"TRS_CODE_COMPLETE path: {trs_code_complete_path}")
    print(f"TRS_CODE_WITHOUT path: {trs_code_without_path}")
    
    # Check if the files exist
    if not Path(trs_code_complete_path).exists() or not Path(trs_code_without_path).exists():
        print("\nWARNING: TRS dictionary files not found!")
        print("Set environment variables TRS_CODE_COMPLETE and TRS_CODE_WITHOUT to test with actual data.")
        print("This is a demonstration of the API - actual validation would require the TRS dictionaries.")
        print()
        
        # Create mock validator to show the API
        class MockTRSValidator:
            def validate_trs_list(self, trs_details_list: List[Dict[str, Any]], document_state: str = None) -> List[TRSValidationResult]:
                """Mock validation that simulates finding directions."""
                results = []
                for i, trs_detail in enumerate(trs_details_list):
                    # Simulate successful validation with found directions
                    township = trs_detail.get('Township', '')
                    range_ = trs_detail.get('Range', '')
                    
                    # Mock finding directions
                    found_township_direction = ""
                    found_range_direction = ""
                    
                    if township == "8":  # Missing direction
                        found_township_direction = "N"
                        trs_detail['Township'] = "8N"
                        trs_detail['TRS'] = trs_detail['TRS'].replace("T8 ", "T8N ")
                    
                    if range_ == "56":  # Missing direction
                        found_range_direction = "W"
                        trs_detail['Range'] = "56W"
                        trs_detail['TRS'] = trs_detail['TRS'].replace("R56 ", "R56W ")
                    
                    if range_ == "65":  # Missing direction
                        found_range_direction = "W"
                        trs_detail['Range'] = "65W"
                        trs_detail['TRS'] = trs_detail['TRS'].replace("R65 ", "R65W ")
                    
                    if township == "5":  # Missing direction
                        found_township_direction = "S"
                        trs_detail['Township'] = "5S"
                        trs_detail['TRS'] = trs_detail['TRS'].replace("T5 ", "T5S ")
                    
                    result = TRSValidationResult(
                        is_valid=True,
                        log_messages=[f"Mock validation successful for TRS {i+1}"],
                        plssid=f"MOCK_PLSSID_{i+1}",
                        successful_trs_code=f"CO_Adams:0080N-0560W-001",
                        found_township_direction=found_township_direction,
                        found_range_direction=found_range_direction
                    )
                    results.append(result)
                return results
        
        validator = MockTRSValidator()
        
    else:
        # Use real validator
        validator = TRSValidator(trs_code_complete_path, trs_code_without_path)
        
        if not validator.is_initialized:
            print("ERROR: TRS Validator could not be initialized with the provided files.")
            return
    
    print("Validating TRS details...")
    
    # Make a copy of original data for comparison
    original_trs_details = [trs.copy() for trs in test_trs_details]
    
    # Validate TRS details (this will update the original list with found directions)
    validation_results = validator.validate_trs_list(test_trs_details, document_state="Colorado")
    
    print("\nValidation Results:")
    print("-" * 30)
    
    for i, (original, updated, result) in enumerate(zip(original_trs_details, test_trs_details, validation_results), 1):
        print(f"\nTRS {i}:")
        print(f"  Valid: {result.is_valid}")
        print(f"  Original: Township={original['Township']}, Range={original['Range']}")
        print(f"  Updated:  Township={updated['Township']}, Range={updated['Range']}")
        
        if result.found_township_direction or result.found_range_direction:
            directions_found = []
            if result.found_township_direction:
                directions_found.append(f"Township direction: {result.found_township_direction}")
            if result.found_range_direction:
                directions_found.append(f"Range direction: {result.found_range_direction}")
            print(f"  Found directions: {', '.join(directions_found)}")
        
        print(f"  Original TRS: {original['TRS']}")
        print(f"  Updated TRS:  {updated['TRS']}")
        
        if result.successful_trs_code:
            print(f"  Successful TRS Code: {result.successful_trs_code}")
        
        print(f"  PLSSID: {result.plssid}")
        
        if result.log_messages:
            print(f"  Log: {'; '.join(result.log_messages[:2])}...")  # Show first 2 log messages
    
    print("\n" + "=" * 50)
    print("Summary of Changes:")
    print("-" * 20)
    
    changes_made = 0
    for i, (original, updated) in enumerate(zip(original_trs_details, test_trs_details), 1):
        if original != updated:
            changes_made += 1
            print(f"TRS {i}: {original['Township']} -> {updated['Township']}, {original['Range']} -> {updated['Range']}")
    
    if changes_made == 0:
        print("No changes were made to the TRS details.")
    else:
        print(f"\nTotal TRS entries updated: {changes_made}")
    
    print("\nThe updated TRS details can now be used in final_result.json or Excel outputs.")


if __name__ == "__main__":
    test_direction_filling() 