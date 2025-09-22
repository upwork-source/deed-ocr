#!/usr/bin/env python3
"""Test script for separate rows Excel export functionality."""

import json
from pathlib import Path
from deed_ocr.utils.excel_export import export_weld_results_to_excel, export_csv_format

# Sample data with multiple grantors and grantees
sample_results = [
    {
        "instrument_number": "4977647",
        "document_type": "OIL & GAS LEASE",
        "recording_date": "08/20/2024",
        "grantors": ["WICKSTROM DONALD L", "WICKSTROM PATRICIA R"],
        "grantees": ["PRH HOLDINGS LLC"],
        "legal_description": "Section: 26 Township: 7 Range: 60 SEE RECORD",
        "notes": "",
        "download_link": "https://weldrecorder.weldgov.com/web/document/DOC788S4723"
    },
    {
        "instrument_number": "1234567",
        "document_type": "DEED",
        "recording_date": "01/15/2024",
        "grantors": ["SMITH JOHN", "SMITH JANE"],
        "grantees": ["JONES ROBERT", "JONES MARY", "JONES FAMILY TRUST"],
        "legal_description": "The North Half of Section 12, Township 5N, Range 68W",
        "notes": "Subject to existing easements",
        "download_link": "https://weldrecorder.weldgov.com/web/document/DOC123456"
    }
]

def test_separate_rows():
    """Test separate rows functionality."""
    print("Testing separate rows Excel/CSV export...")
    
    # Test Excel export
    excel_path = export_weld_results_to_excel(
        sample_results, 
        "test_separate_rows.xlsx",
        include_download_links=False
    )
    print(f"✅ Excel export created: {excel_path}")
    
    # Test CSV export
    csv_path = export_csv_format(sample_results, "test_separate_rows.csv")
    print(f"✅ CSV export created: {csv_path}")
    
    print("\n📊 Expected Row Structure:")
    print("First record (1 grantor × 1 grantee = 1 row):")
    print("  - WICKSTROM DONALD L | 4977647 | PRH HOLDINGS LLC | ...")
    print("  - WICKSTROM PATRICIA R | 4977647 | PRH HOLDINGS LLC | ...")
    
    print("\nSecond record (2 grantors × 3 grantees = 6 rows):")
    print("  - SMITH JOHN | 1234567 | JONES ROBERT | ...")
    print("  - SMITH JOHN | 1234567 | JONES MARY | ...")
    print("  - SMITH JOHN | 1234567 | JONES FAMILY TRUST | ...")
    print("  - SMITH JANE | 1234567 | JONES ROBERT | ...")
    print("  - SMITH JANE | 1234567 | JONES MARY | ...")
    print("  - SMITH JANE | 1234567 | JONES FAMILY TRUST | ...")
    
    print(f"\n📋 Total expected rows: 2 + 6 = 8 rows (plus header)")
    
    print("\n✨ Test completed! Check the generated files to verify the format.")

if __name__ == "__main__":
    test_separate_rows()
