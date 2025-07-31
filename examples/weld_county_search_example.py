#!/usr/bin/env python3
"""
Weld County Search Example

This script demonstrates how to search the Weld County Recorder's database
and download PDF documents from the search results.

Requirements:
1. Set WELD_JSESSIONID environment variable with your session ID
2. Install required packages: pip install requests beautifulsoup4

Example usage:
    python weld_county_search_example.py
"""

import os
import json
from pathlib import Path

# Import the Weld County search functionality
import sys
sys.path.append(str(Path(__file__).parent.parent))

from deed_ocr.utils.weld_search import WeldCountySearcher, search_weld_records, download_weld_pdf


def main():
    """Main example function"""
    
    # Check if JSESSIONID is set
    if not os.getenv('WELD_JSESSIONID'):
        print("Error: Please set the WELD_JSESSIONID environment variable")
        print("Example: export WELD_JSESSIONID='your_session_id_here'")
        return
    
    try:
        # Example 1: Basic search by document number
        print("=== Example 1: Search by Document Number ===")
        search_params = {
            "field_DocumentNumberID": "4977647"
        }
        
        results = search_weld_records(search_params)
        print(f"Found {len(results)} results")
        
        if results:
            print("\nFirst result:")
            print(json.dumps(results[0], indent=2))
            
            # Download the first PDF
            if results[0].get('download_link'):
                print("\nDownloading PDF...")
                pdf_path = download_weld_pdf(
                    results[0]['download_link'],
                    output_dir="./downloads",
                    custom_filename="document_4977647"
                )
                print(f"PDF downloaded to: {pdf_path}")
        
        print("\n" + "="*60 + "\n")
        
        # Example 2: Search by grantor name and date range
        print("=== Example 2: Search by Grantor and Date Range ===")
        search_params = {
            "field_GrantorID-holderInput": "WICKSTROM DONALD L",
            "field_GrantorID-holderValue": "WICKSTROM DONALD L",
            "field_RecordingDateID_DOT_StartDate": "12/12/2002"
        }
        
        results = search_weld_records(search_params)
        print(f"Found {len(results)} results for WICKSTROM DONALD L")
        
        if results:
            # Create a searcher instance for batch downloading
            searcher = WeldCountySearcher()
            
            print("\nDownloading all PDFs...")
            downloaded_files = searcher.download_all_pdfs(
                results, 
                output_dir="./downloads/wickstrom",
                use_instrument_numbers=True
            )
            
            print(f"\nSuccessfully downloaded {len(downloaded_files)} PDFs:")
            for file_path in downloaded_files:
                print(f"  - {file_path}")
        
        print("\n" + "="*60 + "\n")
        
        # Example 3: Search by grantee
        print("=== Example 3: Search by Grantee ===")
        search_params = {
            "field_GranteeID": "COLORADO OIL AND GAS ASSOCIATION"
        }
        
        results = search_weld_records(search_params)
        print(f"Found {len(results)} results for Colorado Oil and Gas Association")
        
        # Just show the results without downloading (could be many)
        for i, result in enumerate(results[:5]):  # Show first 5
            print(f"\nResult {i+1}:")
            print(f"  Instrument: {result.get('instrument_number', 'N/A')}")
            print(f"  Document Type: {result.get('document_type', 'N/A')}")
            print(f"  Recording Date: {result.get('recording_date', 'N/A')}")
            print(f"  Grantors: {', '.join(result.get('grantors', []))}")
            print(f"  Legal Description: {result.get('legal_description', 'N/A')[:100]}...")
        
        if len(results) > 5:
            print(f"\n... and {len(results) - 5} more results")
        
        print("\n" + "="*60 + "\n")
        
        # Example 4: Advanced search with multiple criteria
        print("=== Example 4: Advanced Search ===")
        search_params = {
            "field_RecordingDateID_DOT_StartDate": "01/01/2020",
            "field_RecordingDateID_DOT_EndDate": "12/31/2020",
            "field_selfservice_documentTypes": "DEED",
            "field_PLSSLegalID_DOT_Section": "12",
            "field_PLSSLegalID_DOT_Township": "5N",
            "field_PLSSLegalID_DOT_Range": "68W"
        }
        
        results = search_weld_records(search_params)
        print(f"Found {len(results)} deeds from 2020 in Section 12, T5N R68W")
        
        # Show summary info
        if results:
            doc_types = {}
            for result in results:
                doc_type = result.get('document_type', 'Unknown')
                doc_types[doc_type] = doc_types.get(doc_type, 0) + 1
            
            print("\nDocument types found:")
            for doc_type, count in doc_types.items():
                print(f"  {doc_type}: {count}")
    
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()


def example_single_pdf_download():
    """Example of downloading a single PDF directly"""
    
    # Example download link (replace with actual link from search results)
    download_link = "https://weldrecorder.weldgov.com/web/document/DOC788S4723?search=DOCSEARCH524S12"
    
    try:
        pdf_path = download_weld_pdf(
            download_link,
            output_dir="./single_downloads",
            custom_filename="my_document"
        )
        print(f"PDF downloaded to: {pdf_path}")
    except Exception as e:
        print(f"Download failed: {e}")


if __name__ == "__main__":
    main()
    
    # Uncomment to test single PDF download
    # example_single_pdf_download() 