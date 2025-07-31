#!/usr/bin/env python3
"""
Test script for Stage 3 Mineral Interest Tracking

This script demonstrates how to use the Stage 3 mineral tracking system
with the sample data provided.

Before running this script, make sure you have:
1. Set WELD_JSESSIONID environment variable
2. Set GOOGLE_AI_API_KEY environment variable
3. Installed required packages

Example usage:
    python test_stage3_sample.py
"""

import os
import sys
from pathlib import Path
import json
from dotenv import load_dotenv

# Add current directory to path for imports
sys.path.append(str(Path(__file__).parent))
load_dotenv(override=True)

from stage_3_mineral_tracking import MineralInterestTracker, load_initial_data


def test_with_sample_data():
    """Test the mineral tracking system with the sample data."""
    
    # Check environment variables
    print("WELD_JSESSIONID: ", os.getenv('WELD_JSESSIONID'))
    if not os.getenv('WELD_JSESSIONID'):
        print("❌ Error: Please set the WELD_JSESSIONID environment variable")
        print("Example: export WELD_JSESSIONID='your_session_id_here'")
        return False
    
    if not os.getenv('GOOGLE_AI_API_KEY'):
        print("❌ Error: Please set the GOOGLE_AI_API_KEY environment variable")
        print("Example: export GOOGLE_AI_API_KEY='your_api_key_here'")
        return False
    
    print("🧪 Testing Stage 3 Mineral Interest Tracking")
    print("=" * 60)
    
    # Load sample data
    sample_file = Path("script_3_sample.json")
    if not sample_file.exists():
        print(f"❌ Sample file not found: {sample_file}")
        return False
    
    try:
        properties_data = load_initial_data(sample_file)
        print(f"✅ Loaded sample data with {len(properties_data)} properties:")
        
        for i, property_data in enumerate(properties_data, 1):
            print(f"\n   Property {i}:")
            print(f"   Reception Number: {property_data.get('reception_number')}")
            print(f"   Property: T{property_data.get('Township')} R{property_data.get('Range')} S{property_data.get('Section')}")
            print(f"   Aliquot: {property_data.get('aliquot')}")
            print(f"   County: {property_data.get('County')}")
            print(f"   Document Date: {property_data.get('Document_Date')}")
            print(f"   Gross Acreage: {property_data.get('Gross_Acreage')}")
            print(f"   Initial MI%: {property_data.get('Owners_MI')}%")
            print(f"   Estimated NM: {property_data.get('Estimated_NM')}")
        
        print(f"\n   Note: Grantor names will be retrieved from reception number search")
        
    except Exception as e:
        print(f"❌ Error loading sample data: {e}")
        return False
    
    # Create output directory
    output_dir = Path("./test_stage3_results_william")
    print(f"\n📁 Results will be saved to: {output_dir.absolute()}")
    
    try:
        # Create tracker
        print("\n🔧 Initializing mineral interest tracker...")
        tracker = MineralInterestTracker()
        
        # Run tracking (with safety limit for testing)
        print("\n🚀 Starting mineral interest tracking...")
        print("Note: This may take some time as it downloads and analyzes PDFs")
        
        if len(properties_data) == 1:
            # Single property
            results = tracker.track_mineral_interests(properties_data[0], output_dir)
            
            # Display results
            print("\n" + "=" * 80)
            print("🎉 TRACKING COMPLETED SUCCESSFULLY!")
            print("=" * 80)
            
            print(f"📊 Summary:")
            print(f"   Property: T{properties_data[0].get('Township')} R{properties_data[0].get('Range')} S{properties_data[0].get('Section')}")
            
            # Show initial grantors
            initial_grantors = results.get('initial_grantors', [])
            print(f"   Initial grantor(s) from reception {properties_data[0].get('reception_number')}: {', '.join(initial_grantors)}")
            
            print(f"   Total grantors processed: {results['total_grantors_processed']}")
            
            # Show results for each grantor
            print(f"\n📋 Individual Grantor Results:")
            individual_results = results.get('individual_grantor_results', {})
            total_chain_entries = 0
            for grantor_name, grantor_data in individual_results.items():
                print(f"   📁 {grantor_name}:")
                print(f"      └── Generations: {grantor_data['total_generations']}")
                print(f"      └── Chain entries: {grantor_data['chain_of_title_entries']}")
                print(f"      └── Final owners: {len(grantor_data['final_ownership'])}")
                print(f"      └── CSV: {grantor_data['csv_export']}")
                
                # Show final ownership for this grantor with Estimated_NM
                for i, owner in enumerate(grantor_data['final_ownership'], 1):
                    mi_percentage = owner.get('MI_Percentage', '0%')
                    decimal_value = owner.get('Decimal', 0.0)
                    gross_acreage = owner.get('Gross_Acreage', 0)
                    estimated_nm = owner.get('Estimated_NM', 0)
                    print(f"      └── Owner {i}: {owner['Owner']} - {mi_percentage} (Decimal: {decimal_value:.4f}, Gross: {gross_acreage}, Est. NM: {estimated_nm})")
                
                total_chain_entries += grantor_data['chain_of_title_entries']
            
            print(f"\n📊 Combined Totals:")
            print(f"   └── Total chain of title entries: {total_chain_entries}")
            print(f"   └── Combined results file: {output_dir / 'combined_final_results.json'}")
            
        else:
            # Multiple properties
            results = tracker.track_multiple_properties(properties_data, output_dir)
            
            # Display results
            print("\n" + "=" * 80)
            print("🎉 MULTIPLE PROPERTIES TRACKING COMPLETED SUCCESSFULLY!")
            print("=" * 80)
            
            print(f"📊 Summary:")
            print(f"   Total properties processed: {results['total_properties_processed']}")
            print(f"   Successful: {results['successful_properties']}")
            print(f"   Failed: {results['failed_properties']}")
            
            # Show results for each property
            print(f"\n📋 Individual Property Results:")
            property_results = results.get('individual_property_results', {})
            for property_id, property_data in property_results.items():
                if "error" not in property_data:
                    print(f"\n   📍 {property_data.get('property_description', property_id)}:")
                    print(f"      └── Status: ✅ Success")
                    
                    individual_results = property_data.get('individual_grantor_results', {})
                    total_grantors = len(individual_results)
                    total_final_owners = sum(len(gr.get('final_ownership', [])) for gr in individual_results.values())
                    total_chain_entries = sum(gr.get('chain_of_title_entries', 0) for gr in individual_results.values())
                    
                    print(f"      └── Total grantors: {total_grantors}")
                    print(f"      └── Total final owners: {total_final_owners}")
                    print(f"      └── Total chain entries: {total_chain_entries}")
                    
                    # Show sample final ownership with Estimated_NM
                    for grantor_name, grantor_data in list(individual_results.items())[:1]:  # Show first grantor as example
                        print(f"      └── Sample ownership ({grantor_name}):")
                        for i, owner in enumerate(grantor_data.get('final_ownership', [])[:2], 1):  # Show first 2 owners
                            mi_percentage = owner.get('MI_Percentage', '0%')
                            decimal_value = owner.get('Decimal', 0.0)
                            gross_acreage = owner.get('Gross_Acreage', 0)
                            estimated_nm = owner.get('Estimated_NM', 0)
                            print(f"          {i}. {owner['Owner']} - {mi_percentage} (Gross: {gross_acreage}, Est. NM: {estimated_nm})")
                        if len(grantor_data.get('final_ownership', [])) > 2:
                            print(f"          ... and {len(grantor_data.get('final_ownership', [])) - 2} more owners")
                else:
                    print(f"\n   📍 {property_data.get('property_description', property_id)}:")
                    print(f"      └── Status: ❌ Failed - {property_data.get('error', 'Unknown error')}")
            
            print(f"\n📊 Combined Totals:")
            print(f"   └── Combined results file: {output_dir / 'ALL_PROPERTIES_combined_results.json'}")
        
        print(f"\n📁 Detailed results saved to:")
        if len(properties_data) == 1:
            print(f"   └── Combined results: {output_dir / 'combined_final_results.json'}")
        else:
            print(f"   └── Combined results: {output_dir / 'ALL_PROPERTIES_combined_results.json'}")
        
        # List property/grantor directories
        if len(properties_data) == 1:
            grantor_dirs = [d for d in output_dir.glob("GRANTOR_*") if d.is_dir()]
            if grantor_dirs:
                print(f"   └── Individual grantor folders: {len(grantor_dirs)} folders created")
                for grantor_dir in sorted(grantor_dirs):
                    grantor_name = grantor_dir.name.replace("GRANTOR_", "").replace("_", " ")
                    generation_dirs = [d for d in grantor_dir.glob("generation_*") if d.is_dir()]
                    print(f"       └── {grantor_name}: {len(generation_dirs)} generations processed")
        else:
            property_dirs = [d for d in output_dir.glob("PROPERTY_*") if d.is_dir()]
            if property_dirs:
                print(f"   └── Individual property folders: {len(property_dirs)} folders created")
                for property_dir in sorted(property_dirs):
                    property_name = property_dir.name
                    grantor_dirs = [d for d in property_dir.glob("GRANTOR_*") if d.is_dir()]
                    print(f"       └── {property_name}: {len(grantor_dirs)} grantors processed")
                
        # Show LLM analysis files across all properties/grantors
        llm_analysis_dirs = list(output_dir.glob("**/llm_analysis"))
        total_analyses = sum(len(list(d.glob("*.json"))) for d in llm_analysis_dirs if d.is_dir())
        if total_analyses > 0:
            print(f"   └── LLM Analysis files: {total_analyses} documents analyzed across all properties/grantors")
        
        return True
        
    except KeyboardInterrupt:
        print("\n⚠️  Process interrupted by user")
        return False
    except Exception as e:
        print(f"\n❌ Error during tracking: {e}")
        import traceback
        traceback.print_exc()
        return False


def validate_sample_data():
    """Validate that the sample data has all required fields."""
    print("🔍 Validating sample data format...")
    
    sample_file = Path("script_3_sample.json")
    if not sample_file.exists():
        print(f"❌ Sample file not found: {sample_file}")
        return False
    
    try:
        with open(sample_file, 'r') as f:
            data = json.load(f)
        
        # Handle both single object and array
        if isinstance(data, list):
            properties_data = data
        else:
            properties_data = [data]
        
        required_fields = [
            "reception_number", "Township", "Range", "Section", 
            "aliquot", "County", "Document_Date", "Gross_Acreage", 
            "Owners_MI", "Estimated_NM"
        ]
        
        print(f"   Validating {len(properties_data)} properties...")
        
        for i, property_data in enumerate(properties_data, 1):
            print(f"\n   🔍 Property {i}:")
            missing_fields = []
            for field in required_fields:
                if field not in property_data:
                    missing_fields.append(field)
            
            if missing_fields:
                print(f"   ❌ Property {i} missing required fields: {', '.join(missing_fields)}")
                return False
            
            # Validate Estimated_NM calculation
            gross_acreage = property_data.get("Gross_Acreage", 0)
            owners_mi = property_data.get("Owners_MI", 0)
            estimated_nm = property_data.get("Estimated_NM", 0)
            expected_nm = gross_acreage * (owners_mi / 100.0)
            
            if abs(estimated_nm - expected_nm) > 0.01:  # Allow small rounding differences
                print(f"   ⚠️ Property {i} Estimated_NM mismatch: {estimated_nm} (expected: {expected_nm:.2f})")
                print(f"      Calculation: {gross_acreage} * {owners_mi}% = {expected_nm:.2f}")
            else:
                print(f"   ✅ Property {i} validation passed - Estimated_NM calculation correct")
        
        print(f"\n✅ All {len(properties_data)} properties validation passed")
        print(f"   All required fields present: {', '.join(required_fields)}")
        return True
        
    except Exception as e:
        print(f"❌ Error validating sample data: {e}")
        return False


def main():
    """Main test function."""
    print("🧪 Stage 3 Mineral Interest Tracking - Test Suite")
    print("=" * 60)
    
    # Validate sample data
    if not validate_sample_data():
        sys.exit(1)
    
    # Run the test
    success = test_with_sample_data()
    
    if success:
        print("\n✅ Test completed successfully!")
        print("\nNext steps:")
        print("1. Review the results in the test_stage3_results directory")
        print("2. Check the PDF downloads and analysis results")
        print("3. Verify the ownership chain tracking")
        print("4. Run with your own data using: python stage_3_mineral_tracking.py your_data.json")
    else:
        print("\n❌ Test failed. Please check the error messages above.")
        sys.exit(1)


if __name__ == "__main__":
    main() 