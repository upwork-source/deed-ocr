#!/usr/bin/env python3
"""
Test script to demonstrate the enhanced grantee extraction functionality.
This shows the difference between regular search and detailed grantee search.
"""

import json
import sys
import os

# Add the deed_ocr package to the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '.'))

from deed_ocr.utils.weld_search import search_weld_records

def test_grantee_extraction():
    """Test the detailed grantee extraction functionality."""
    
    # Example search parameters for HEISER WILLIAM
    search_params = {
        "field_GrantorID-holderInput": "HEISER WILLIAM",
        "field_GrantorID-holderValue": "HEISER WILLIAM",
        "field_RecordingDateID_DOT_StartDate": "10/20/2022"
    }
    
    print("Testing Weld County Grantee Extraction")
    print("=" * 50)
    
    try:
        # First, search without detailed grantees
        print("\n1. Regular search (grantees from search results only):")
        results_basic = search_weld_records(search_params, fetch_detailed_grantees=False)
        
        if results_basic:
            print(f"Found {len(results_basic)} results")
            for i, result in enumerate(results_basic, 1):
                print(f"\nResult {i}:")
                print(f"  Instrument: {result.get('instrument_number')}")
                print(f"  Document Type: {result.get('document_type')}")
                print(f"  Grantees (basic): {result.get('grantees', [])}")
                print(f"  Total grantees: {len(result.get('grantees', []))}")
        else:
            print("No results found")
            
        print("\n" + "=" * 50)
        
        # Now search with detailed grantees
        print("\n2. Enhanced search (with detailed grantees from document pages):")
        results_detailed = search_weld_records(search_params, fetch_detailed_grantees=True)
        
        if results_detailed:
            print(f"Found {len(results_detailed)} results")
            for i, result in enumerate(results_detailed, 1):
                print(f"\nResult {i}:")
                print(f"  Instrument: {result.get('instrument_number')}")
                print(f"  Document Type: {result.get('document_type')}")
                print(f"  Grantees (detailed): {result.get('grantees', [])}")
                print(f"  Total grantees: {len(result.get('grantees', []))}")
                
                # Show the difference if we have basic results to compare
                if i <= len(results_basic):
                    basic_grantees = set(results_basic[i-1].get('grantees', []))
                    detailed_grantees = set(result.get('grantees', []))
                    additional_grantees = detailed_grantees - basic_grantees
                    
                    if additional_grantees:
                        print(f"  Additional grantees found: {list(additional_grantees)}")
                    else:
                        print(f"  No additional grantees found")
        else:
            print("No results found")
            
    except Exception as e:
        print(f"Error during search: {e}")
        print("\nMake sure you have:")
        print("1. Set the WELD_JSESSIONID environment variable")
        print("2. Have a valid session with the Weld County system")
        
    print("\n" + "=" * 50)
    print("Test completed!")

if __name__ == "__main__":
    test_grantee_extraction()