#!/usr/bin/env python3
"""
Test script to validate the fixes for:
1. Property matching for multiple properties with same reception number
2. OGL Reception Number using document reception number instead of initial
"""

import sys
from pathlib import Path

# Add the parent directory to the path to import deed_ocr modules
sys.path.append(str(Path(__file__).parent))

from stage_3_mineral_tracking import export_final_ownership_csv

def main():
    print("Testing the fixes for property matching and OGL Reception Number...")
    
    # Export with the fixed function
    results_dir = Path("results_stage_33")
    output_csv = "final_ownership2_fixed.csv"
    
    try:
        export_final_ownership_csv(results_dir, output_csv)
        print(f"✅ Export completed successfully: {output_csv}")
        
        # Read and display the results
        with open(output_csv, 'r') as f:
            lines = f.readlines()
            
        print(f"\n📊 Results summary:")
        print(f"   Total records: {len(lines) - 1}")  # Subtract header
        
        print(f"\n📄 First few records:")
        for i, line in enumerate(lines[:7]):  # Show header + first 6 records
            print(f"   {line.strip()}")
        
        # Check for both properties
        property_1_found = False
        property_2_found = False
        reception_4862416_found = False
        
        for line in lines[1:]:  # Skip header
            if "6N,61W,12,E2" in line:
                property_1_found = True
            if "7N,60W,32,W2" in line:
                property_2_found = True
            if "4862416" in line:
                reception_4862416_found = True
        
        print(f"\n🔍 Validation results:")
        print(f"   Property 1 (6N,61W,12,E2) found: {'✅' if property_1_found else '❌'}")
        print(f"   Property 2 (7N,60W,32,W2) found: {'✅' if property_2_found else '❌'}")
        print(f"   Document reception 4862416 found: {'✅' if reception_4862416_found else '❌'}")
        
        if property_1_found and property_2_found and reception_4862416_found:
            print(f"\n🎉 All fixes appear to be working correctly!")
        else:
            print(f"\n⚠️  Some issues may still exist.")
        
    except Exception as e:
        print(f"❌ Error during export: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()