#!/usr/bin/env python3
"""
CLI Tool for Querying Ownership Database

Usage:
    python query_ownership_db.py --owner "MIZNER CONNIE JO"
    python query_ownership_db.py --property "5N-66W-23-NW"
    python query_ownership_db.py --list-owners
    python query_ownership_db.py --list-properties
    python query_ownership_db.py --stats
    python query_ownership_db.py --validate
    python query_ownership_db.py --owner "MIZNER CONNIE JO" --export owner_report.csv
"""

import argparse
import sys
from pathlib import Path
from deed_ocr.database import OwnershipDatabase


def print_owner_info(db: OwnershipDatabase, owner_name: str):
    """Print detailed information about an owner."""
    owner = db.find_owner(owner_name)
    
    if not owner:
        print(f"❌ Owner not found: {owner_name}")
        print(f"\nDid you mean one of these?")
        # Find similar names
        all_owners = db.list_all_owners()
        search_term = owner_name.upper()
        similar = [o for o in all_owners if search_term in o or any(word in o for word in search_term.split())]
        for similar_name in similar[:5]:
            print(f"  - {similar_name}")
        return
    
    print(f"\n{'='*80}")
    print(f"OWNER: {owner['owner_name']}")
    print(f"{'='*80}")
    print(f"Raw Name: {owner.get('owner_name_raw', 'N/A')}")
    print(f"Total Properties Owned: {owner['total_properties_owned']}")
    print(f"Date Created: {owner.get('date_created', 'N/A')}")
    print(f"Last Updated: {owner.get('last_updated', 'N/A')}")
    
    print(f"\n📋 PROPERTIES OWNED:")
    print(f"{'-'*80}")
    
    if not owner['properties']:
        print("  (No properties)")
    else:
        for i, prop in enumerate(owner['properties'], 1):
            print(f"\n  {i}. {prop['property_id']}")
            print(f"     Township: {prop['township']}, Range: {prop['range']}, "
                  f"Section: {prop['section']}, Aliquot: {prop['aliquot']}")
            print(f"     Interest: {prop['interest_percentage']:.2f}%")
            print(f"     Evidence: Reception #{prop.get('evidence_reception_number', 'N/A')}")
            print(f"     Recording Date: {prop.get('evidence_recording_date', 'N/A')}")
            print(f"     Date Acquired: {prop.get('date_acquired', 'N/A')}")
    
    print(f"\n{'-'*80}")


def print_property_info(db: OwnershipDatabase, property_key: str):
    """Print detailed information about a property."""
    prop = db.find_property(property_key)
    
    if not prop:
        print(f"❌ Property not found: {property_key}")
        print(f"\nAvailable properties:")
        for p in db.list_all_properties()[:10]:
            print(f"  - {p}")
        if len(db.list_all_properties()) > 10:
            print(f"  ... and {len(db.list_all_properties()) - 10} more")
        return
    
    print(f"\n{'='*80}")
    print(f"PROPERTY: {prop['property_id']}")
    print(f"{'='*80}")
    print(f"Township: {prop['township']}")
    print(f"Range: {prop['range']}")
    print(f"Section: {prop['section']}")
    print(f"Aliquot: {prop['aliquot']}")
    print(f"County: {prop.get('county', 'N/A')}")
    print(f"Total Ownership Accounted: {prop['total_ownership_accounted']:.2f}%")
    print(f"Date Created: {prop.get('date_created', 'N/A')}")
    print(f"Last Updated: {prop.get('last_updated', 'N/A')}")
    print(f"Last Stage 3 Run: {prop.get('last_stage3_run_id', 'N/A')}")
    
    print(f"\n👥 CURRENT OWNERS:")
    print(f"{'-'*80}")
    
    if not prop['current_owners']:
        print("  (No owners)")
    else:
        for i, owner in enumerate(prop['current_owners'], 1):
            print(f"\n  {i}. {owner['owner_name']}")
            print(f"     Raw Name: {owner.get('owner_name_raw', 'N/A')}")
            print(f"     Interest: {owner['interest_percentage']:.2f}%")
            print(f"     Evidence: Reception #{owner.get('evidence_reception_number', 'N/A')}")
            print(f"     Recording Date: {owner.get('evidence_recording_date', 'N/A')}")
            print(f"     Date Acquired: {owner.get('date_acquired', 'N/A')}")
    
    print(f"\n{'-'*80}")


def list_owners(db: OwnershipDatabase):
    """List all owners in the database."""
    owners = db.list_all_owners()
    
    print(f"\n{'='*80}")
    print(f"ALL OWNERS ({len(owners)} total)")
    print(f"{'='*80}\n")
    
    for i, owner_name in enumerate(owners, 1):
        owner = db.find_owner(owner_name)
        prop_count = owner['total_properties_owned']
        print(f"{i:3d}. {owner_name:<50} ({prop_count} properties)")


def list_properties(db: OwnershipDatabase):
    """List all properties in the database."""
    properties = db.list_all_properties()
    
    print(f"\n{'='*80}")
    print(f"ALL PROPERTIES ({len(properties)} total)")
    print(f"{'='*80}\n")
    
    for i, prop_key in enumerate(properties, 1):
        prop = db.find_property(prop_key)
        owner_count = len(prop['current_owners'])
        total_pct = prop['total_ownership_accounted']
        print(f"{i:3d}. {prop_key:<30} ({owner_count} owners, {total_pct:.1f}% total)")


def show_stats(db: OwnershipDatabase):
    """Show database statistics."""
    stats = db.get_stats()
    
    print(f"\n{'='*80}")
    print(f"DATABASE STATISTICS")
    print(f"{'='*80}")
    print(f"Total Owners: {stats['total_owners']}")
    print(f"Total Properties: {stats['total_properties']}")
    print(f"Total Changes Logged: {stats['total_changes']}")
    print(f"Total Syncs: {stats['total_syncs']}")
    print(f"Last Sync: {stats['last_sync']}")
    print(f"Database Location: {stats['database_location']}")
    print(f"{'='*80}\n")


def validate_db(db: OwnershipDatabase):
    """Validate database integrity."""
    print(f"\n{'='*80}")
    print(f"DATABASE VALIDATION")
    print(f"{'='*80}\n")
    
    issues = db.validate_databases()
    
    if not issues:
        print("✅ No issues found - database is consistent!")
    else:
        print(f"⚠️  Found {len(issues)} issue(s):\n")
        for i, issue in enumerate(issues, 1):
            print(f"{i}. {issue}")
    
    print(f"\n{'-'*80}\n")


def main():
    parser = argparse.ArgumentParser(
        description='Query Ownership Database',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Find owner and their properties
  python query_ownership_db.py --owner "MIZNER CONNIE JO"
  
  # Find property and its owners
  python query_ownership_db.py --property "5N-66W-23-NW"
  
  # List all owners
  python query_ownership_db.py --list-owners
  
  # List all properties
  python query_ownership_db.py --list-properties
  
  # Show database statistics
  python query_ownership_db.py --stats
  
  # Validate database integrity
  python query_ownership_db.py --validate
  
  # Export owner report to CSV
  python query_ownership_db.py --owner "MIZNER CONNIE JO" --export owner_report.csv
  
  # Export property report to CSV
  python query_ownership_db.py --property "5N-66W-23-NW" --export property_report.csv
        """
    )
    
    parser.add_argument('--db-dir', default='./ownership_database',
                       help='Database directory (default: ./ownership_database)')
    parser.add_argument('--owner', help='Look up owner by name')
    parser.add_argument('--property', help='Look up property by key (e.g., 5N-66W-23-NW)')
    parser.add_argument('--list-owners', action='store_true', help='List all owners')
    parser.add_argument('--list-properties', action='store_true', help='List all properties')
    parser.add_argument('--stats', action='store_true', help='Show database statistics')
    parser.add_argument('--validate', action='store_true', help='Validate database integrity')
    parser.add_argument('--export', help='Export report to CSV file')
    
    args = parser.parse_args()
    
    # Check if database exists
    db_path = Path(args.db_dir)
    if not db_path.exists():
        print(f"❌ Database directory not found: {db_path}")
        print(f"\nTo create the database, run Stage 3 with --use-database flag:")
        print(f"  python stage_3_mineral_tracking.py input.csv --use-database")
        sys.exit(1)
    
    # Load database
    print(f"📂 Loading database from: {db_path}")
    db = OwnershipDatabase(args.db_dir)
    
    # Execute commands
    if args.owner:
        print_owner_info(db, args.owner)
        if args.export:
            db.export_owner_report(args.owner, args.export)
            print(f"\n✅ Report exported to: {args.export}")
    
    elif args.property:
        print_property_info(db, args.property)
        if args.export:
            db.export_property_report(args.property, args.export)
            print(f"\n✅ Report exported to: {args.export}")
    
    elif args.list_owners:
        list_owners(db)
    
    elif args.list_properties:
        list_properties(db)
    
    elif args.stats:
        show_stats(db)
    
    elif args.validate:
        validate_db(db)
    
    else:
        parser.print_help()
        print(f"\n💡 Tip: Start with --stats to see what's in the database")


if __name__ == "__main__":
    main()

