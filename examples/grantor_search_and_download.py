#!/usr/bin/env python3
"""
Grantor Search and Download Script

This script:
1. Searches for a specific instrument number
2. Extracts all grantor names from the results
3. For each grantor, performs a comprehensive search
4. Downloads all PDFs organized by grantor folders
5. Saves all results as JSON files

Requirements:
1. Set WELD_JSESSIONID environment variable with your session ID
2. Install required packages: pip install requests beautifulsoup4

Example usage:
    python grantor_search_and_download.py 1650511
    python grantor_search_and_download.py 1650511 --output-dir ./grantor_results
"""

import os
import sys
import json
import argparse
from pathlib import Path
from typing import List, Dict, Any
import re

# Import the Weld County search functionality
sys.path.append(str(Path(__file__).parent.parent))

from deed_ocr.utils.weld_search import WeldCountySearcher, search_weld_records, WeldCountySearchError


def clean_grantor_name(name: str) -> str:
    """
    Clean grantor name for use as folder name.
    
    Args:
        name: Raw grantor name
        
    Returns:
        Cleaned name suitable for folder naming
    """
    # Remove special characters and normalize spaces
    cleaned = re.sub(r'[^\w\s-]', '', name)
    cleaned = re.sub(r'\s+', '_', cleaned.strip())
    cleaned = cleaned.upper()
    
    # Limit length and remove trailing underscores
    cleaned = cleaned[:50].rstrip('_')
    
    return cleaned or "UNKNOWN_GRANTOR"


def search_instrument_and_extract_grantors(instrument_number: str) -> tuple[List[str], List[str]]:
    """
    Search for a specific instrument number and extract all grantor names and recording dates.
    
    Args:
        instrument_number: The instrument number to search for
        
    Returns:
        Tuple of (unique grantor names, unique recording dates)
    """
    print(f"🔍 Searching for instrument number: {instrument_number}")
    
    search_params = {
        "field_DocumentNumberID": instrument_number
    }
    
    try:
        results = search_weld_records(search_params)
        print(f"Found {len(results)} results for instrument {instrument_number}")
        
        if not results:
            print("❌ No results found for this instrument number")
            return [], []
        
        # Extract all unique grantor names and recording dates
        all_grantors = set()
        all_recording_dates = set()
        
        for result in results:
            # Extract grantors
            grantors = result.get('grantors', [])
            for grantor in grantors:
                if grantor and grantor.strip():
                    all_grantors.add(grantor.strip())
            
            # Extract recording dates
            recording_date = result.get('recording_date')
            if recording_date and recording_date.strip():
                all_recording_dates.add(recording_date.strip())
        
        grantors_list = list(all_grantors)
        recording_dates_list = list(all_recording_dates)
        
        print(f"📋 Found {len(grantors_list)} unique grantors:")
        for i, grantor in enumerate(grantors_list, 1):
            print(f"  {i}. {grantor}")
        
        print(f"📅 Found {len(recording_dates_list)} unique recording dates:")
        for i, date in enumerate(recording_dates_list, 1):
            print(f"  {i}. {date}")
        
        return grantors_list, recording_dates_list
        
    except WeldCountySearchError as e:
        print(f"❌ Search failed: {e}")
        return [], []


def search_grantor_records(grantor_name: str, searcher: WeldCountySearcher, 
                          recording_dates: List[str] = None) -> List[Dict[str, Any]]:
    """
    Search for all records for a specific grantor, optionally filtered by recording dates.
    
    Args:
        grantor_name: Name of the grantor to search for
        searcher: WeldCountySearcher instance
        recording_dates: Optional list of recording dates to include in search
        
    Returns:
        List of search results for the grantor
    """
    date_info = ""
    if recording_dates:
        date_info = f" (including recording dates: {', '.join(recording_dates)})"
    
    print(f"\n🔍 Searching records for grantor: {grantor_name}{date_info}")
    
    # Search using both holder input and value for better results
    search_params = {
        "field_GrantorID-holderInput": grantor_name,
        "field_GrantorID-holderValue": grantor_name,
        "field_GrantorID": grantor_name
    }
    
    # Add recording date search if provided
    if recording_dates and len(recording_dates) > 0:
        # Use the first recording date as start date for broader search
        # This will find records around the time of the original transaction
        search_params["field_RecordingDateID_DOT_StartDate"] = recording_dates[0]
        print(f"  📅 Using recording date filter: starting from {recording_dates[0]}")
    
    try:
        results = searcher.search(search_params)
        print(f"Found {len(results)} records for {grantor_name}")
        
        # If we have recording dates, also show how many match the specific dates
        if recording_dates:
            matching_dates = 0
            for result in results:
                result_date = result.get('recording_date', '')
                if result_date in recording_dates:
                    matching_dates += 1
            if matching_dates > 0:
                print(f"  🎯 {matching_dates} records match the original transaction dates")
        
        return results
        
    except WeldCountySearchError as e:
        print(f"❌ Search failed for {grantor_name}: {e}")
        return []


def save_grantor_results(grantor_name: str, results: List[Dict[str, Any]], output_dir: Path, 
                        recording_dates: List[str] = None, instrument_number: str = None):
    """
    Save grantor search results to JSON file.
    
    Args:
        grantor_name: Name of the grantor
        results: Search results
        output_dir: Output directory
        recording_dates: Optional recording dates used in search
        instrument_number: Optional original instrument number
    """
    clean_name = clean_grantor_name(grantor_name)
    grantor_dir = output_dir / clean_name
    grantor_dir.mkdir(parents=True, exist_ok=True)
    
    json_file = grantor_dir / f"{clean_name}_results.json"
    
    # Prepare data for JSON export
    export_data = {
        "grantor_name": grantor_name,
        "search_date": "2024",  # You might want to add actual timestamp
        "original_instrument_number": instrument_number,
        "recording_dates_filter": recording_dates,
        "total_records": len(results),
        "records": results
    }
    
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(export_data, f, indent=2, ensure_ascii=False)
    
    print(f"💾 Saved {len(results)} records to: {json_file}")


def download_grantor_pdfs(grantor_name: str, results: List[Dict[str, Any]], 
                         searcher: WeldCountySearcher, output_dir: Path) -> List[str]:
    """
    Download all PDFs for a grantor's records.
    
    Args:
        grantor_name: Name of the grantor
        results: Search results containing download links
        searcher: WeldCountySearcher instance
        output_dir: Base output directory
        
    Returns:
        List of downloaded file paths
    """
    clean_name = clean_grantor_name(grantor_name)
    grantor_dir = output_dir / clean_name / "pdfs"
    grantor_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"📥 Downloading PDFs for {grantor_name} to: {grantor_dir}")
    
    # Filter results that have download links
    downloadable_results = [r for r in results if r.get('download_link')]
    
    if not downloadable_results:
        print(f"⚠️  No downloadable PDFs found for {grantor_name}")
        return []
    
    print(f"Found {len(downloadable_results)} downloadable documents")
    
    try:
        downloaded_files = searcher.download_all_pdfs(
            downloadable_results,
            output_dir=str(grantor_dir),
            use_instrument_numbers=True
        )
        
        print(f"✅ Downloaded {len(downloaded_files)} PDFs for {grantor_name}")
        return downloaded_files
        
    except Exception as e:
        print(f"❌ Error downloading PDFs for {grantor_name}: {e}")
        return []


def main():
    """Main function to orchestrate the grantor search and download process."""
    
    parser = argparse.ArgumentParser(description='Search by instrument number and download all grantor records')
    parser.add_argument('instrument_number', help='Instrument number to search for')
    parser.add_argument('--output-dir', '-o', default='./grantor_results', 
                       help='Output directory for results (default: ./grantor_results)')
    parser.add_argument('--max-grantors', '-m', type=int, default=None,
                       help='Maximum number of grantors to process (for testing)')
    
    args = parser.parse_args()
    
    # Check if JSESSIONID is set
    if not os.getenv('WELD_JSESSIONID'):
        print("❌ Error: Please set the WELD_JSESSIONID environment variable")
        print("Example: export WELD_JSESSIONID='your_session_id_here'")
        sys.exit(1)
    
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print("="*80)
    print("🏛️  WELD COUNTY GRANTOR SEARCH AND DOWNLOAD")
    print("="*80)
    
    try:
        # Step 1: Search for the instrument number and extract grantors and recording dates
        grantors, recording_dates = search_instrument_and_extract_grantors(args.instrument_number)
        
        if not grantors:
            print("❌ No grantors found. Exiting.")
            sys.exit(1)
        
        # Apply grantor limit if specified
        if args.max_grantors:
            grantors = grantors[:args.max_grantors]
            print(f"🔄 Processing first {len(grantors)} grantors (limited by --max-grantors)")
        
        # Step 2: Create searcher instance for all subsequent operations
        searcher = WeldCountySearcher()
        
        # Step 3: Process each grantor
        total_downloaded = 0
        summary_data = {
            "instrument_number": args.instrument_number,
            "recording_dates": recording_dates,
            "total_grantors": len(grantors),
            "grantors_processed": []
        }
        
        for i, grantor_name in enumerate(grantors, 1):
            print(f"\n{'='*60}")
            print(f"📁 Processing Grantor {i}/{len(grantors)}: {grantor_name}")
            print(f"{'='*60}")
            
            # Search for all records for this grantor, including recording date context
            grantor_results = search_grantor_records(grantor_name, searcher, recording_dates)
            
            if not grantor_results:
                print(f"⚠️  No records found for {grantor_name}")
                continue
            
            # Save results to JSON
            save_grantor_results(grantor_name, grantor_results, output_dir, 
                               recording_dates, args.instrument_number)
            
            # Download PDFs
            downloaded_files = download_grantor_pdfs(
                grantor_name, grantor_results, searcher, output_dir
            )
            
            total_downloaded += len(downloaded_files)
            
            # Add to summary
            summary_data["grantors_processed"].append({
                "name": grantor_name,
                "records_found": len(grantor_results),
                "pdfs_downloaded": len(downloaded_files),
                "folder": clean_grantor_name(grantor_name)
            })
            
            print(f"✅ Completed processing {grantor_name}")
        
        # Step 4: Save summary report
        summary_file = output_dir / "summary_report.json"
        with open(summary_file, 'w', encoding='utf-8') as f:
            json.dump(summary_data, f, indent=2, ensure_ascii=False)
        
        # Final summary
        print(f"\n{'='*80}")
        print("📊 FINAL SUMMARY")
        print(f"{'='*80}")
        print(f"🔍 Instrument Number: {args.instrument_number}")
        print(f"👥 Total Grantors Found: {len(grantors)}")
        print(f"📂 Output Directory: {output_dir.absolute()}")
        print(f"📥 Total PDFs Downloaded: {total_downloaded}")
        print(f"📄 Summary Report: {summary_file}")
        
        print(f"\n📋 Grantor Processing Summary:")
        for grantor_data in summary_data["grantors_processed"]:
            print(f"  • {grantor_data['name']}: {grantor_data['records_found']} records, "
                  f"{grantor_data['pdfs_downloaded']} PDFs downloaded")
        
        print(f"\n✅ All processing completed successfully!")
        
    except KeyboardInterrupt:
        print(f"\n⚠️  Process interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main() 