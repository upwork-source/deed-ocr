#!/usr/bin/env python3
"""
Simple test script for grantor search functionality.

This script demonstrates how to use the grantor search and download functionality
with a specific instrument number.
"""

import os
import sys
from pathlib import Path

# Import the Weld County search functionality
sys.path.append(str(Path(__file__).parent.parent))

from deed_ocr.utils.weld_search import search_weld_records, WeldCountySearcher, WeldCountySearchError


def test_instrument_search(instrument_number: str = "1650511"):
    """Test searching for an instrument number and showing grantors."""
    
    if not os.getenv('WELD_JSESSIONID'):
        print("❌ Error: Please set the WELD_JSESSIONID environment variable")
        return
    
    print(f"🔍 Testing search for instrument number: {instrument_number}")
    
    try:
        # Search for the instrument
        search_params = {
            "field_DocumentNumberID": instrument_number
        }
        
        results = search_weld_records(search_params)
        print(f"Found {len(results)} results")
        
        if results:
            print("\n📋 Results:")
            for i, result in enumerate(results, 1):
                print(f"\nResult {i}:")
                print(f"  Instrument: {result.get('instrument_number', 'N/A')}")
                print(f"  Document Type: {result.get('document_type', 'N/A')}")
                print(f"  Recording Date: {result.get('recording_date', 'N/A')}")
                print(f"  Grantors: {', '.join(result.get('grantors', []))}")
                print(f"  Grantees: {', '.join(result.get('grantees', []))}")
                print(f"  Legal Description: {result.get('legal_description', 'N/A')[:100]}...")
                print(f"  Download Link: {'Yes' if result.get('download_link') else 'No'}")
            
            # Extract unique grantors and recording dates
            all_grantors = set()
            all_recording_dates = set()
            for result in results:
                grantors = result.get('grantors', [])
                for grantor in grantors:
                    if grantor and grantor.strip():
                        all_grantors.add(grantor.strip())
                
                recording_date = result.get('recording_date')
                if recording_date and recording_date.strip():
                    all_recording_dates.add(recording_date.strip())
            
            print(f"\n👥 Unique grantors found ({len(all_grantors)}):")
            for grantor in sorted(all_grantors):
                print(f"  • {grantor}")
            
            print(f"\n📅 Recording dates found ({len(all_recording_dates)}):")
            for date in sorted(all_recording_dates):
                print(f"  • {date}")
            
            print(f"\n🔗 When searching each grantor, the system will use recording date")
            print(f"   filters starting from: {sorted(all_recording_dates)[0] if all_recording_dates else 'N/A'}")
            
            print(f"\n💡 To run the full grantor search and download, use:")
            print(f"   python examples/grantor_search_and_download.py {instrument_number}")
            
        else:
            print("❌ No results found for this instrument number")
    
    except WeldCountySearchError as e:
        print(f"❌ Search failed: {e}")
    except Exception as e:
        print(f"❌ Unexpected error: {e}")


if __name__ == "__main__":
    # Test with the specific instrument number
    if len(sys.argv) > 1:
        instrument_number = sys.argv[1]
    else:
        instrument_number = "1650511"
    
    test_instrument_search(instrument_number) 