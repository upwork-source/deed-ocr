#!/usr/bin/env python3
"""
Test script for CSV input functionality in Stage 3 mineral tracking.
"""

import sys
from pathlib import Path
import json

# Add the parent directory to the path to import stage_3_mineral_tracking
sys.path.append(str(Path(__file__).parent))

from stage_3_mineral_tracking import load_initial_data

def test_csv_loading():
    """Test CSV loading functionality."""
    print("Testing CSV input functionality...")
    
    csv_file = Path("stage3_sample.csv")
    
    if not csv_file.exists():
        print(f"❌ CSV file not found: {csv_file}")
        return False
    
    try:
        # Load the CSV data
        properties_data = load_initial_data(csv_file)
        
        print(f"✅ Successfully loaded {len(properties_data)} properties from CSV")
        
        # Print the loaded data for verification
        for i, prop in enumerate(properties_data, 1):
            print(f"\nProperty {i}:")
            print(f"  Reception Number: {prop.get('reception_number')}")
            print(f"  Township: {prop.get('Township')}")
            print(f"  Range: {prop.get('Range')}")
            print(f"  Section: {prop.get('Section')}")
            print(f"  Aliquot: {prop.get('aliquot')}")
            print(f"  County: {prop.get('County')}")
            print(f"  Document Date: {prop.get('Document_Date')}")
            print(f"  Gross Acreage: {prop.get('Gross_Acreage')}")
            print(f"  Owners MI: {prop.get('Owners_MI')}")
            print(f"  Estimated NM: {prop.get('Estimated_NM')}")
        
        # Validate the data structure
        for i, prop in enumerate(properties_data, 1):
            if 'reception_number' not in prop:
                print(f"❌ Property {i}: Missing reception_number")
                return False
            if not prop.get('Township'):
                print(f"❌ Property {i}: Missing Township")
                return False
            if not prop.get('Range'):
                print(f"❌ Property {i}: Missing Range")
                return False
            if not prop.get('Section'):
                print(f"❌ Property {i}: Missing Section")
                return False
        
        print("\n✅ All properties have required fields")
        
        # Save as JSON to compare format
        json_output = Path("csv_converted_to_json.json")
        with open(json_output, 'w') as f:
            json.dump(properties_data, f, indent=2)
        print(f"✅ Converted data saved to: {json_output}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error loading CSV: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

def test_backward_compatibility():
    """Test that JSON loading still works."""
    print("\n" + "="*50)
    print("Testing JSON backward compatibility...")
    
    # Create a simple JSON file for testing
    json_data = {
        "reception_number": "1650511",
        "Township": "7N",
        "Range": "60W",
        "Section": "32",
        "aliquot": "W2",
        "County": "Weld",
        "Document_Date": "1974-09-26",
        "Gross_Acreage": 640,
        "Owners_MI": 100,
        "Estimated_NM": 640
    }
    
    json_file = Path("test_stage3_json.json")
    with open(json_file, 'w') as f:
        json.dump(json_data, f, indent=2)
    
    try:
        properties_data = load_initial_data(json_file)
        print(f"✅ Successfully loaded {len(properties_data)} properties from JSON")
        
        # Clean up
        json_file.unlink()
        
        return True
        
    except Exception as e:
        print(f"❌ Error loading JSON: {str(e)}")
        return False

if __name__ == "__main__":
    print("Stage 3 CSV Input Test")
    print("="*50)
    
    csv_success = test_csv_loading()
    json_success = test_backward_compatibility()
    
    print("\n" + "="*50)
    print("TEST RESULTS:")
    print(f"CSV Loading: {'✅ PASS' if csv_success else '❌ FAIL'}")
    print(f"JSON Compatibility: {'✅ PASS' if json_success else '❌ FAIL'}")
    
    if csv_success and json_success:
        print("\n🎉 All tests passed! Stage 3 now supports CSV input.")
        print("\nUsage examples:")
        print("  python stage_3_mineral_tracking.py stage3_sample.csv --output-dir ./results")
        print("  python stage_3_mineral_tracking.py script_3_sample.json --output-dir ./results  # Still works")
    else:
        print("\n❌ Some tests failed. Please check the implementation.")
        sys.exit(1)