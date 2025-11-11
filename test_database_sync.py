#!/usr/bin/env python3
"""
Test Database Sync with Existing Results

This script tests the ownership database by syncing existing Stage 3 results.
"""

import sys
from pathlib import Path
from deed_ocr.database import OwnershipDatabase

def main():
    print("="*80)
    print("TESTING OWNERSHIP DATABASE WITH EXISTING RESULTS")
    print("="*80)
    
    # Initialize database
    db_dir = "./test_ownership_database"
    print(f"\n📂 Initializing database in: {db_dir}")
    db = OwnershipDatabase(db_dir)
    
    # Test with existing results
    results_dir = Path("./results_stage_okt")
    
    if not results_dir.exists():
        print(f"❌ Results directory not found: {results_dir}")
        print("   Please ensure results_stage_okt exists")
        sys.exit(1)
    
    print(f"📁 Syncing from: {results_dir}")
    
    try:
        # Find grantor directories
        grantor_dirs = list(results_dir.glob("GRANTOR_*"))
        
        if not grantor_dirs:
            print("❌ No GRANTOR directories found")
            sys.exit(1)
        
        print(f"✅ Found {len(grantor_dirs)} grantor directories\n")
        
        # Sync each directory
        for i, grantor_dir in enumerate(grantor_dirs, 1):
            print(f"[{i}/{len(grantor_dirs)}] Syncing: {grantor_dir.name}")
            try:
                db.sync_from_stage3_results(grantor_dir, run_id=f"test_sync_{i}")
                print(f"  ✅ Success")
            except Exception as e:
                print(f"  ⚠️  Error: {e}")
        
        # Show stats
        print(f"\n{'='*80}")
        print("DATABASE STATISTICS")
        print(f"{'='*80}")
        stats = db.get_stats()
        for key, value in stats.items():
            print(f"  {key}: {value}")
        
        # Validate database
        print(f"\n{'='*80}")
        print("VALIDATING DATABASE")
        print(f"{'='*80}")
        issues = db.validate_databases()
        if issues:
            print(f"⚠️  Found {len(issues)} issues:")
            for issue in issues:
                print(f"  - {issue}")
        else:
            print("✅ No issues found - database is consistent!")
        
        # Show some sample data
        print(f"\n{'='*80}")
        print("SAMPLE OWNER DATA")
        print(f"{'='*80}")
        
        owners = db.list_all_owners()
        if owners:
            print(f"\nTotal Owners: {len(owners)}")
            print(f"\nFirst few owners:")
            for owner_name in owners[:5]:
                owner = db.find_owner(owner_name)
                prop_count = owner['total_properties_owned']
                print(f"  - {owner_name} ({prop_count} properties)")
        
        print(f"\n{'='*80}")
        print("SAMPLE PROPERTY DATA")
        print(f"{'='*80}")
        
        properties = db.list_all_properties()
        if properties:
            print(f"\nTotal Properties: {len(properties)}")
            print(f"\nFirst few properties:")
            for prop_key in properties[:5]:
                prop = db.find_property(prop_key)
                owner_count = len(prop['current_owners'])
                total_pct = prop['total_ownership_accounted']
                print(f"  - {prop_key} ({owner_count} owners, {total_pct:.1f}% total)")
        
        # Test specific queries
        print(f"\n{'='*80}")
        print("TESTING SPECIFIC QUERIES")
        print(f"{'='*80}")
        
        # Test owner query
        if owners:
            test_owner = owners[0]
            print(f"\n🔍 Query: Owner '{test_owner}'")
            owner_data = db.find_owner(test_owner)
            if owner_data:
                print(f"  ✅ Found owner with {len(owner_data['properties'])} properties")
                for prop in owner_data['properties'][:2]:
                    print(f"     - {prop['property_id']}: {prop['interest_percentage']:.2f}%")
        
        # Test property query
        if properties:
            test_prop = properties[0]
            print(f"\n🔍 Query: Property '{test_prop}'")
            prop_data = db.find_property(test_prop)
            if prop_data:
                print(f"  ✅ Found property with {len(prop_data['current_owners'])} owners")
                for owner in prop_data['current_owners'][:2]:
                    print(f"     - {owner['owner_name']}: {owner['interest_percentage']:.2f}%")
        
        print(f"\n{'='*80}")
        print("✅ DATABASE TEST COMPLETED SUCCESSFULLY")
        print(f"{'='*80}")
        print(f"\n💡 To query the database, use:")
        print(f"   python query_ownership_db.py --db-dir {db_dir} --stats")
        print(f"   python query_ownership_db.py --db-dir {db_dir} --owner \"{owners[0] if owners else 'OWNER_NAME'}\"")
        
    except Exception as e:
        print(f"\n❌ Error during testing: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

