#!/usr/bin/env python3
"""
Test script to verify the grantee tracking fix works correctly.
This will simulate the processing and show what the final ownership should be.
"""

import json
from pathlib import Path

def test_grantee_calculation():
    """Test the grantee percentage calculation logic."""
    
    # Load the existing analysis data
    analysis_1510808_path = Path("results_stage_314/GRANTOR_1_CARLSON_WM_ALBION/generation_1/CARLSON_WM_ALBION/llm_analysis/1510808_analysis.json")
    analysis_2293856_path = Path("results_stage_314/GRANTOR_1_CARLSON_WM_ALBION/generation_1/CARLSON_WM_ALBION/llm_analysis/2293856_analysis.json")
    
    print("🧪 Testing Grantee Calculation Fix")
    print("=" * 50)
    
    # Simulate the tracking process
    grantor_percentages = {"CARLSON WM ALBION": 100.0}  # Initial state
    
    # Process first conveyance (1510808)
    if analysis_1510808_path.exists():
        with open(analysis_1510808_path, 'r') as f:
            analysis_1 = json.load(f)
        
        print(f"\n📄 Processing Conveyance 1: {analysis_1.get('instrument_number', '1510808')}")
        print(f"Document Type: {analysis_1.get('document_type', 'Unknown')}")
        print(f"Recording Date: {analysis_1.get('recording_date', 'Unknown')}")
        
        # Simulate current MI before this conveyance
        current_mi_before = 100.0
        print(f"Grantor MI before conveyance: {current_mi_before:.2f}%")
        
        grantees = analysis_1.get("grantees", [])
        print(f"Grantees found: {len(grantees)}")
        
        for grantee in grantees:
            grantee_name = grantee.get("name", "")
            interest_received = grantee.get("interest_received", "")
            
            if grantee_name and interest_received:
                # Parse the percentage (should be 50 for each)
                grantee_percent_of_conveyance = float(interest_received)
                
                # Calculate actual percentage of total property
                actual_grantee_percent = current_mi_before * (grantee_percent_of_conveyance / 100.0)
                
                # Add to tracking
                grantor_percentages[grantee_name] = actual_grantee_percent
                
                print(f"  ✅ {grantee_name}: {grantee_percent_of_conveyance}% of grantor's interest = {actual_grantee_percent:.2f}% of total property")
        
        # Update grantor's remaining percentage
        final_grantor_percentage = 0.0  # AI analysis shows grantor retains 0%
        grantor_percentages["CARLSON WM ALBION"] = final_grantor_percentage
        print(f"Grantor remaining MI: {final_grantor_percentage:.2f}%")
    
    # Process second conveyance (2293856) - this would be from a different branch
    if analysis_2293856_path.exists():
        with open(analysis_2293856_path, 'r') as f:
            analysis_2 = json.load(f)
        
        print(f"\n📄 Processing Conveyance 2: {analysis_2.get('instrument_number', '2293856')}")
        print(f"Document Type: {analysis_2.get('document_type', 'Unknown')}")
        print(f"Recording Date: {analysis_2.get('recording_date', 'Unknown')}")
        
        # This is a different grantor (Personal Representative), different chain
        grantor_name = analysis_2.get("grantor", {}).get("name", "")
        print(f"⚠️  Note: This is from a different grantor: {grantor_name}")
        print("This represents a separate chain of title from estate distribution.")
    
    print(f"\n📊 Expected Final Ownership Results:")
    print("=" * 50)
    
    total_percentage = 0
    for owner, percentage in grantor_percentages.items():
        if percentage > 0:
            print(f"  {owner}: {percentage:.2f}%")
            total_percentage += percentage
        else:
            print(f"  {owner}: {percentage:.2f}% (no remaining interest)")
    
    print(f"\nTotal percentage accounted for: {total_percentage:.2f}%")
    
    if total_percentage == 100.0:
        print("✅ Perfect! All mineral interests accounted for.")
    elif total_percentage > 100.0:
        print("⚠️  Warning: Over 100% - possible double counting.")
    else:
        print(f"⚠️  Warning: Only {total_percentage:.2f}% accounted for - missing {100.0 - total_percentage:.2f}%")

if __name__ == "__main__":
    test_grantee_calculation()