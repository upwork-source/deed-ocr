#!/usr/bin/env python3
"""
Stage 3: Mineral Interest Ownership Tracking Script

This script tracks mineral interest ownership through time by:
1. Starting with initial ownership data from JSON
2. Searching Weld County records for each owner
3. Filtering documents by allowed document types from list_docs.py
4. Downloading and processing PDFs chronologically
5. Using Gemini AI to analyze if documents convey the specific mineral interest
6. Tracking ownership changes through time
7. Repeating until no more conveyances are found

Requirements:
1. Set WELD_JSESSIONID environment variable
2. Set GOOGLE_AI_API_KEY environment variable
3. Install required packages: pip install requests beautifulsoup4 google-generativeai

Example usage:
    python stage_3_mineral_tracking.py script_3_sample.json --output-dir ./stage3_results
"""

import os
import sys
import json
import argparse
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime
import time
import logging
from fractions import Fraction
import re
import pandas as pd
from dotenv import load_dotenv
import csv


# Add the parent directory to the path to import deed_ocr modules
sys.path.append(str(Path(__file__).parent))
load_dotenv(override=True)

from deed_ocr.utils.weld_search import WeldCountySearcher, WeldCountySearchError
from deed_ocr.utils.list_docs import list_doc  # Import document type filter list
from deed_ocr.ocr.gemini_ocr import create_gemini_ocr_engine, GeminiOCRError
from deed_ocr.workflow import process_deed_pdf_simple

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def clean_name_for_search(name: str) -> str:
    """
    Clean a name for search purposes by removing common variations.
    
    Args:
        name: Name to clean
        
    Returns:
        Cleaned name suitable for searching
    """
    if not name:
        return ""
    
    cleaned = str(name).strip()
    
    # Remove common suffixes/prefixes
    suffixes_to_remove = [
        " a/k/a", " AKA", " aka",
        " a/k/a ", " AKA ", " aka ",
        ", single", ", married", 
        ", Single", ", Married",
        ", SINGLE", ", MARRIED"
    ]
    
    for suffix in suffixes_to_remove:
        if suffix in cleaned:
            # Take the part before the first occurrence
            cleaned = cleaned.split(suffix)[0].strip()
            break
    
    return cleaned


def parse_fraction(fraction_str: str) -> float:
    """
    Parse a fraction string and return as a decimal.
    
    Args:
        fraction_str: String like "1/2", "0.25", "25%", "undivided 1/8"
        
    Returns:
        Float representation of the fraction
    """
    if not fraction_str or str(fraction_str).lower() in ['none', 'null', '']:
        return 0.0
    
    # Clean the string
    clean_str = str(fraction_str).lower().strip()
    
    # Remove common prefixes/suffixes
    clean_str = re.sub(r'^(an?\s+)?(undivided\s+)?', '', clean_str)
    clean_str = re.sub(r'\s+(interest|rights?|estate)$', '', clean_str)
    
    # Handle percentage
    if '%' in clean_str:
        try:
            return float(clean_str.replace('%', '')) / 100.0
        except:
            return 0.0
    
    # Handle decimal
    try:
        if '/' not in clean_str and '.' in clean_str:
            return float(clean_str)
    except:
        pass
    
    # Handle fractions
    try:
        # Look for fraction pattern like "1/2", "3/8", etc.
        fraction_match = re.search(r'(\d+)\s*/\s*(\d+)', clean_str)
        if fraction_match:
            numerator = int(fraction_match.group(1))
            denominator = int(fraction_match.group(2))
            return float(Fraction(numerator, denominator))
    except:
        pass
    
    # Handle special cases
    if 'all' in clean_str or 'entire' in clean_str or '100' in clean_str:
        return 1.0
    if 'half' in clean_str:
        return 0.5
    if 'quarter' in clean_str:
        return 0.25
    
    # Default to 0 if can't parse
    return 0.0


def format_fraction(decimal_value: float) -> str:
    """
    Format a decimal value as a fraction string.
    
    Args:
        decimal_value: Decimal value to convert
        
    Returns:
        Formatted fraction string
    """
    if decimal_value == 0:
        return "0"
    if decimal_value == 1.0:
        return "All (100%)"
    
    # Convert to fraction
    frac = Fraction(decimal_value).limit_denominator(64)
    
    if frac.denominator == 1:
        return f"{frac.numerator}"
    else:
        percentage = decimal_value * 100
        return f"{frac.numerator}/{frac.denominator} ({percentage:.1f}%)"


def calculate_new_ownership(current_percentage: float, conveyed_fraction: str, reserved_fraction: str = None) -> Tuple[float, float]:
    """
    Calculate new ownership percentages after a conveyance.
    
    Args:
        current_percentage: Current ownership percentage (0-1)
        conveyed_fraction: Fraction being conveyed as string
        reserved_fraction: Fraction being reserved as string
        
    Returns:
        Tuple of (amount_conveyed, amount_retained)
    """
    conveyed = parse_fraction(conveyed_fraction)
    reserved = parse_fraction(reserved_fraction) if reserved_fraction else 0.0
    
    # If specific amounts are given, use them
    if conveyed > 0:
        amount_conveyed = current_percentage * conveyed
        amount_retained = current_percentage - amount_conveyed
    elif reserved > 0:
        amount_retained = current_percentage * reserved
        amount_conveyed = current_percentage - amount_retained
    else:
        # If "all" is conveyed and nothing is reserved
        if conveyed_fraction and 'all' in str(conveyed_fraction).lower():
            amount_conveyed = current_percentage
            amount_retained = 0.0
        else:
            amount_conveyed = 0.0
            amount_retained = current_percentage
    
    return amount_conveyed, amount_retained


class ChainOfTitleEntry:
    """Represents a single entry in the chain of title."""
    
    def __init__(self, grantor: str = "", rec_no: str = "", grantee: str = "", 
                 township: str = "", range_val: str = "", section: str = "", 
                 aliquot: str = "", mi_grantee: float = 0.0, mi_grantor: float = 0.0, 
                 examiner_notes: str = "", **kwargs):
        self.grantor = grantor
        self.rec_no = rec_no
        self.grantee = grantee
        self.township = township
        self.range = range_val
        self.section = section
        self.aliquot = aliquot
        self.mi_grantee = mi_grantee
        self.mi_grantor = mi_grantor
        self.examiner_notes = examiner_notes
        
        # Additional metadata for tracking
        self.generation = kwargs.get('generation', 0)
        self.pdf_path = kwargs.get('pdf_path', '')
        self.analysis_path = kwargs.get('analysis_path', '')
        self.recording_date = kwargs.get('recording_date', '')
        self.processing_order = kwargs.get('processing_order', 0)
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for CSV export with simplified format."""
        return {
            'Grantor': self.grantor,
            'Rec. No.': self.rec_no,
            'Grantee': self.grantee,
            'Township': self.township,
            'Range': self.range,
            'Section': self.section,
            'Aliquot': self.aliquot,
            'Recording Date': self.recording_date,
            'Examiner Notes': self.examiner_notes,
            'MI Grantee': f"{self.mi_grantee:.2f}%" if self.mi_grantee > 0 else "",
            'MI Grantor': f"{self.mi_grantor:.2f}%" if self.mi_grantor > 0 else ""
        }


class MineralInterestTracker:
    """Tracks mineral interest ownership changes through time."""
    
    def __init__(self, api_key: Optional[str] = None, jsessionid: Optional[str] = None):
        """
        Initialize the tracker.
        
        Args:
            api_key: Google AI API key
            jsessionid: Weld County session ID
        """
        self.api_key = api_key or os.getenv("GOOGLE_AI_API_KEY")
        self.jsessionid = jsessionid or os.getenv("WELD_JSESSIONID")
        
        if not self.api_key:
            raise ValueError("Google AI API key is required. Set GOOGLE_AI_API_KEY environment variable.")
        if not self.jsessionid:
            raise ValueError("Weld County session ID is required. Set WELD_JSESSIONID environment variable.")
        
        self.searcher = WeldCountySearcher(self.jsessionid)
        self.ocr_engine = create_gemini_ocr_engine(self.api_key, model="gemini-2.5-flash")
        
        # Chain of title tracking
        self.chain_of_title: List[ChainOfTitleEntry] = []
        
    def analyze_mineral_conveyance(self, pdf_path: str, target_property: Dict[str, Any], search_result: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Analyze a PDF to determine if it conveys mineral interest for the target property.
        
        Args:
            pdf_path: Path to the PDF file
            target_property: Dictionary with Township, Range, Section, aliquot info
            search_result: Optional search result data from Weld County (includes expected grantees)
            
        Returns:
            Dictionary with conveyance analysis results
        """
        try:
            # Use the new Gemini method for mineral conveyance analysis
            analysis = self.ocr_engine.analyze_mineral_conveyance(pdf_path, target_property, search_result)
            return analysis
            
        except Exception as e:
            logger.error(f"Error analyzing PDF {pdf_path}: {str(e)}")
            return {
                "error": str(e),
                "property_match": False,
                "conveys_mineral_interest": False
            }
    
    def search_grantor_records(self, grantor_name: str, start_date: str = None) -> List[Dict[str, Any]]:
        """
        Search for all records for a grantor starting from a specific date.
        
        Args:
            grantor_name: Name of the grantor
            start_date: Start date in MM/DD/YYYY format
            
        Returns:
            List of search results sorted chronologically
        """
        try:
            logger.info(f"Searching records for grantor: {grantor_name}")
            if start_date:
                logger.info(f"Starting from date: {start_date}")
            
            search_params = {
                "field_GrantorID-holderInput": grantor_name,
                "field_GrantorID-holderValue": grantor_name,
                "field_GrantorID": grantor_name
            }
            
            if start_date:
                search_params["field_RecordingDateID_DOT_StartDate"] = start_date
            
            results = self.searcher.search(search_params, fetch_detailed_grantees=True)
            
            # Sort results chronologically by recording_date
            def parse_date(date_str):
                try:
                    return datetime.strptime(date_str, "%m/%d/%Y")
                except:
                    return datetime.min
            
            sorted_results = sorted(results, key=lambda x: parse_date(x.get('recording_date', '')))
            
            logger.info(f"Found {len(sorted_results)} records for {grantor_name}")
            return sorted_results
            
        except WeldCountySearchError as e:
            logger.error(f"Error searching for {grantor_name}: {str(e)}")
            return []
    
    def download_and_analyze_pdfs(self, search_results: List[Dict[str, Any]], 
                                 target_property: Dict[str, Any], 
                                 output_dir: Path, generation: int = 0, 
                                 initial_reception_number: str = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Download PDFs and analyze them for mineral interest conveyances.
        Updates target_property MI percentage immediately after each analysis.
        
        Args:
            search_results: List of search results with download links (should be chronologically sorted)
            target_property: Target property information (will be updated with new MI percentages)
            output_dir: Directory to save PDFs and analysis
            generation: Current generation number
            initial_reception_number: Initial reception number to skip
            
        Returns:
            Tuple of (List of analysis results for relevant conveyances, updated target_property)
        """
        conveyances = []
        pdfs_dir = output_dir / "pdfs"
        analysis_dir = output_dir / "llm_analysis"
        pdfs_dir.mkdir(parents=True, exist_ok=True)
        analysis_dir.mkdir(parents=True, exist_ok=True)
        
        # Create a copy of target_property to modify
        current_target_property = target_property.copy()
        current_mi = current_target_property.get("Owners_MI", 100.0)
        
        logger.info(f"📊 Processing {len(search_results)} documents chronologically (by recording_date)")
        logger.info(f"🎯 Starting MI percentage: {current_mi:.2f}%")
        
        for i, result in enumerate(search_results):
            download_link = result.get('download_link')
            if not download_link:
                continue
            
            instrument_number = result.get('instrument_number', f'doc_{i}')
            recording_date = result.get('recording_date', 'Unknown')
            
            # Skip if this is the same as initial reception number
            if initial_reception_number and instrument_number == initial_reception_number:
                logger.info(f"⏭️  Skipping initial reception number: {instrument_number}")
                continue
            
            logger.info(f"\n📄 Processing {i+1}/{len(search_results)}: {instrument_number} (Recorded: {recording_date})")
            
            try:
                pdf_filename = f"{instrument_number}.pdf"
                pdf_path = pdfs_dir / pdf_filename
                analysis_filename = f"{instrument_number}_analysis.json"
                analysis_path = analysis_dir / analysis_filename
                
                # Check if PDF already exists
                downloaded_new = False
                if pdf_path.exists():
                    logger.info(f"📁 PDF already exists: {instrument_number}")
                    downloaded_path = str(pdf_path)
                else:
                    # Download PDF
                    logger.info(f"⬇️  Downloading: {instrument_number}")
                    downloaded_path = self.searcher.download_pdf(
                        download_link, 
                        str(pdfs_dir), 
                        instrument_number
                    )
                    downloaded_new = True
                
                # Check if analysis already exists
                if analysis_path.exists():
                    logger.info(f"📊 Loading existing analysis: {instrument_number}")
                    with open(analysis_path, 'r') as f:
                        analysis = json.load(f)
                else:
                    # Analyze the PDF with current MI percentage
                    logger.info(f"🤖 Analyzing with AI: {instrument_number}, Current Owner_MI: {current_mi:.2f}%")
                    analysis = self.analyze_mineral_conveyance(downloaded_path, current_target_property, result)
                    
                    # Save LLM analysis output
                    with open(analysis_path, 'w') as f:
                        json.dump(analysis, f, indent=2)
                    logger.info(f"💾 Saved analysis: {analysis_path}")
                
                # Add metadata from search result
                analysis.update({
                    "instrument_number": instrument_number,
                    "search_result": result,
                    "pdf_path": downloaded_path,
                    "analysis_path": str(analysis_path),
                    "generation": generation,
                    "recording_date": recording_date,
                    "processing_order": i + 1
                })
                
                # Check if this is a relevant conveyance
                is_ownership_transfer = (
                    analysis.get("property_match") and 
                    analysis.get("conveys_interest") 
                )
                
                if is_ownership_transfer:
                    conveyances.append(analysis)
                    logger.info(f"✅ Found relevant ownership transfer: {instrument_number} ({analysis.get('document_type', 'Unknown')})")
                    
                    # **IMMEDIATELY UPDATE MI PERCENTAGE FOR NEXT ANALYSIS**
                    conveyance_analysis = analysis.get("conveyance_analysis", {})
                    if conveyance_analysis:
                        final_grantor_str = conveyance_analysis.get("final_grantor_owner_percentage", "0")
                        if final_grantor_str:
                            try:
                                final_grantor_percentage = parse_fraction(str(final_grantor_str))
                                
                                # Update current MI for next analysis
                                old_mi = current_mi
                                current_mi = final_grantor_percentage
                                current_target_property["Owners_MI"] = current_mi
                                
                                logger.info(f"🔄 MI UPDATED: {old_mi:.2f}% → {current_mi:.2f}% (for next analysis)")
                                
                            except Exception as e:
                                logger.warning(f"Failed to parse final_grantor_owner_percentage '{final_grantor_str}': {e}")
                                
                elif analysis.get("property_match") and analysis.get("conveys_interest"):
                    conveyances.append(analysis)  # Still add to track leases
                    logger.info(f"ℹ️  Found lease (not ownership transfer): {instrument_number} ({analysis.get('document_type', 'Unknown')})")
                else:
                    logger.info(f"❌ Not relevant: {instrument_number}")
                
                # Small delay to be respectful (only if we downloaded)
                if downloaded_new:
                    time.sleep(1)
                
            except Exception as e:
                logger.error(f"Error processing {result.get('instrument_number', 'unknown')}: {str(e)}")
                continue
        
        logger.info(f"\n📊 Batch complete. Final MI percentage: {current_mi:.2f}%")
        logger.info(f"🎯 Found {len(conveyances)} relevant conveyances processed chronologically")
        
        return conveyances, current_target_property
    
    def add_initial_entry(self, initial_data: Dict[str, Any], grantor_names: List[str]):
        """Add initial entry to chain of title with 100% MI Grantor."""
        for grantor in grantor_names:
            entry = ChainOfTitleEntry(
                grantor=grantor,
                rec_no=initial_data.get('reception_number', ''),
                grantee="",  # Empty for initial entry
                township=initial_data.get('Township', ''),
                range_val=initial_data.get('Range', ''),
                section=initial_data.get('Section', ''),
                aliquot=initial_data.get('aliquot', ''),
                mi_grantee=0.0,  # Empty for initial entry
                mi_grantor=100.0,  # Initial MI Grantor is 100%
                examiner_notes="",  # Empty for initial entry
                generation=0
            )
            self.chain_of_title.append(entry)
    
    def add_conveyance_entry(self, conveyance: Dict[str, Any], current_grantor_mi: float, generation: int, target_property: Dict[str, Any] = None):
        """Add conveyance entry to chain of title based on analysis results.
        Creates separate rows for each grantee with individual MI percentages."""
        
        # Only add entry if property matches
        if not conveyance.get("property_match", False):
            logger.info("Property does not match - no chain of title entry added")
            return
        
        grantor_name = conveyance.get("grantor", {}).get("name", "")
        instrument_number = conveyance.get("instrument_number", "")
        
        # Get property details - prefer target_property, then search_result
        search_result = conveyance.get("search_result", {})
        
        # Use target property details if available (most reliable), otherwise search result
        if target_property:
            township = target_property.get("Township", "")
            range_val = target_property.get("Range", "")
            section = target_property.get("Section", "")
            aliquot = target_property.get("aliquot", "")
        else:
            township = search_result.get("township", "")
            range_val = search_result.get("range", "")
            section = search_result.get("section", "")
            aliquot = search_result.get("aliquot", "")
        
        # Use analysis_notes as examiner notes
        examiner_notes = conveyance.get("analysis_notes", "")
        
        if conveyance.get("conveys_interest", False):
            # Interest is conveyed - create separate entry for each grantee
            grantees = conveyance.get("grantees", [])
            
            if grantees:
                # Get final grantor percentage from analysis
                final_grantor_percentage = 0.0
                conveyance_analysis = conveyance.get("conveyance_analysis", {})
                if conveyance_analysis:
                    final_grantor_str = conveyance_analysis.get("final_grantor_owner_percentage", "0")
                    final_grantor_percentage = parse_fraction(str(final_grantor_str))
                
                # Create separate entry for each grantee
                for grantee in grantees:
                    grantee_name = grantee.get("name", "")
                    if grantee_name:
                        # Parse individual interest received
                        interest_received = grantee.get("interest_received", "")
                        individual_grantee_percent = 0.0
                        if interest_received:
                            individual_grantee_percent = parse_fraction(interest_received)
                        
                        # Create entry for this specific grantee
                        entry = ChainOfTitleEntry(
                            grantor=grantor_name,
                            rec_no=instrument_number,
                            grantee=grantee_name,  # Individual grantee name
                            township=township,
                            range_val=range_val,
                            section=section,
                            aliquot=aliquot,
                            mi_grantee=individual_grantee_percent,  # Individual percentage
                            mi_grantor=final_grantor_percentage,    # Same for all entries from this conveyance
                            examiner_notes=examiner_notes,
                            generation=generation,
                            pdf_path=conveyance.get("pdf_path", ""),
                            analysis_path=conveyance.get("analysis_path", ""),
                            recording_date=conveyance.get("recording_date", ""),
                            processing_order=conveyance.get("processing_order", 0)
                        )
                        
                        self.chain_of_title.append(entry)
                        logger.info(f"Added conveyance entry: {grantor_name} -> {grantee_name} "
                                   f"(MI Grantee: {individual_grantee_percent:.2f}%, MI Grantor: {final_grantor_percentage:.2f}%)")
            else:
                logger.warning(f"Conveys interest but no grantees found for {instrument_number}")
        else:
            # Interest is NOT conveyed (grantor reserves) - MI Grantor stays the same
            logger.info(f"Property matches but no interest conveyed - grantor reserves percentage: {current_grantor_mi:.2f}%")
    
    def export_chain_of_title(self, output_dir: Path):
        """Export chain of title to CSV format, sorted chronologically."""
        # Create DataFrames
        chain_data = [entry.to_dict() for entry in self.chain_of_title]
        df = pd.DataFrame(chain_data)
        
        if len(df) > 0:
            # Convert recording date to datetime for proper sorting
            def parse_date_for_sort(date_str):
                try:
                    if date_str and str(date_str).strip():
                        return datetime.strptime(str(date_str), "%m/%d/%Y")
                    else:
                        return datetime.min
                except:
                    return datetime.min
            
            df['_sort_date'] = df['Recording Date'].apply(parse_date_for_sort)
            
            # Sort chronologically by recording date, then by reception number
            df_sorted = df.sort_values(['_sort_date', 'Rec. No.'], na_position='last')
            
            # Remove the temporary sort column
            df_sorted = df_sorted.drop(columns=['_sort_date'])
        else:
            df_sorted = df
        
        # Export to CSV
        csv_path = output_dir / "chain_of_title.csv"
        df_sorted.to_csv(csv_path, index=False)
        logger.info(f"📊 Chain of title exported to CSV (chronologically sorted): {csv_path}")
        
        return csv_path
    
    def search_by_reception_number(self, reception_number: str) -> List[str]:
        """
        Search for a document by reception number and extract grantor names.
        
        Args:
            reception_number: Reception/instrument number to search for
            
        Returns:
            List of grantor names found in the document
        """
        try:
            logger.info(f"Searching for reception number: {reception_number}")
            
            search_params = {
                "field_DocumentNumberID": reception_number
            }
            
            results = self.searcher.search(search_params, fetch_detailed_grantees=True)
            
            if not results:
                logger.warning(f"No results found for reception number: {reception_number}")
                return []
            
            # Extract all unique grantor names
            grantor_names = set()
            for result in results:
                grantors = result.get('grantors', [])
                for grantor in grantors:
                    if grantor and grantor.strip():
                        grantor_names.add(grantor.strip())
            
            grantor_list = list(grantor_names)
            logger.info(f"Found {len(grantor_list)} grantor(s) for reception {reception_number}: {grantor_list}")
            
            return grantor_list
            
        except Exception as e:
            logger.error(f"Error searching for reception number {reception_number}: {str(e)}")
            return []
    
    def track_mineral_interests(self, initial_data: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
        """
        Main function to track mineral interests through time.
        Creates separate analysis for each initial grantor.
        
        Args:
            initial_data: Initial ownership data from JSON
            output_dir: Output directory for results
            
        Returns:
            Complete tracking results for all grantors
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Step 1: Get actual grantor names from reception number
        reception_number = initial_data.get("reception_number")
        if not reception_number:
            raise ValueError("reception_number is required in initial data")
        
        logger.info(f"Step 1: Looking up grantor names for reception number: {reception_number}")
        grantor_names = self.search_by_reception_number(reception_number)
        if not grantor_names:
            raise ValueError(f"No grantor names found for reception number: {reception_number}")
        
        logger.info(f"Found initial grantors: {grantor_names}")
        
        # Initialize target property for analysis (shared across all grantors)
        target_property = {
            "Township": initial_data.get("Township"),
            "Range": initial_data.get("Range"),
            "Section": initial_data.get("Section"),
            "aliquot": initial_data.get("aliquot"),
            "County": initial_data.get("County")
        }
        
        # Process each initial grantor independently
        all_grantor_results = {}
        combined_processing_log = []
        
        logger.info(f"\nStep 2: Processing each initial grantor independently")
        logger.info(f"{'='*80}")
        
        for grantor_idx, initial_grantor in enumerate(grantor_names, 1):
            logger.info(f"\nPROCESSING GRANTOR {grantor_idx}/{len(grantor_names)}: {initial_grantor}")
            logger.info(f"{'='*80}")
            
            # Create separate output directory for this grantor
            grantor_output_dir = output_dir / f"GRANTOR_{grantor_idx}_{initial_grantor.replace(' ', '_')}"
            grantor_output_dir.mkdir(parents=True, exist_ok=True)
            
            # Reset chain of title for this grantor
            self.chain_of_title = []
            
            # Add initial entry for this specific grantor
            self.add_initial_entry(initial_data, [initial_grantor])
            
            # Track this grantor's ownership percentage - start with 100%
            grantor_percentages = {initial_grantor: 100.0}
            
            # Copy target property for this grantor's analysis
            grantor_target_property = target_property.copy()
            grantor_target_property["Owners_MI"] = 100.0  # Each grantor starts with 100%
            
            # Track processing for this grantor
            grantor_processing_log = []
            all_grantees = set()
            
            # Process generations for this specific grantor
            generation = 0
            grantors_to_process = [initial_grantor]
            processed_grantors = set()
            processed_documents = set()  # Track all processed instrument numbers
            latest_recording_date = initial_data.get("Document_Date")  # Start with original date
            
            logger.info(f"Starting tracking for {initial_grantor} (100% MI)")
            
            while grantors_to_process and generation < 10:  # Safety limit
                generation += 1
                logger.info(f"\n{'-'*60}")
                logger.info(f"GRANTOR {grantor_idx} - GENERATION {generation}")
                if generation == 1:
                    logger.info(f"Processing {len(grantors_to_process)} INITIAL grantors: {grantors_to_process}")
                else:
                    logger.info(f"Processing {len(grantors_to_process)} grantors (former GRANTEES from Gen {generation-1}): {grantors_to_process}")
                logger.info(f"{'-'*60}")
                
                next_generation_grantors = []
                generation_conveyances = []
                generation_grantees = {}  # Track grantees found in this generation: {name: max_percentage}
                
                for grantor_name in grantors_to_process:
                    # Skip if already processed
                    if grantor_name in processed_grantors:
                        continue
                    
                    processed_grantors.add(grantor_name)
                    current_mi = grantor_percentages.get(grantor_name, 0.0)
                    
                    # Skip if grantor has no remaining interest
                    if current_mi <= 0:
                        logger.info(f"Grantor {grantor_name} has no remaining MI ({current_mi:.2f}%) - skipping")
                        continue
                    
                    logger.info(f"\nProcessing grantor: {grantor_name} (Current MI: {current_mi:.2f}%)")
                    
                    # Clean the name for search
                    search_name = clean_name_for_search(grantor_name)
                    start_date = latest_recording_date  # Use progressive date
                    
                    # Convert date format if needed (YYYY-MM-DD to MM/DD/YYYY)
                    if start_date and "-" in start_date:
                        try:
                            date_obj = datetime.strptime(start_date, "%Y-%m-%d")
                            start_date = date_obj.strftime("%m/%d/%Y")
                        except:
                            pass
                    
                    logger.info(f"🔍 Searching from date: {start_date} (Generation {generation})")
                    
                    # Search for records
                    search_results = self.search_grantor_records(search_name, start_date)
                    
                    if not search_results:
                        logger.info(f"No records found for {grantor_name}")
                        continue
                    
                    # Filter documents by allowed types AND remove already processed documents
                    allowed_doc_types = [doc_type.upper() for doc_type in list_doc]
                    
                    filtered_search_results = []
                    filtered_count = 0
                    duplicate_count = 0
                    filtered_doc_types = set()
                    
                    for result in search_results:
                        instrument_number = result.get("instrument_number", "")
                        doc_type = result.get("document_type", "").upper().strip()
                        
                        # Skip if already processed in previous generations
                        if instrument_number in processed_documents:
                            duplicate_count += 1
                            logger.debug(f"⏭️  Skipping already processed document: {instrument_number}")
                            continue
                        
                        # Filter by document type
                        if doc_type in allowed_doc_types:
                            filtered_search_results.append(result)
                        else:
                            filtered_count += 1
                            if doc_type:
                                filtered_doc_types.add(doc_type)
                    
                    logger.info(f"Document filtering for {grantor_name}: {len(search_results)} total → {len(filtered_search_results)} allowed ({filtered_count} doc types + {duplicate_count} duplicates filtered out)")
                    
                    if filtered_doc_types:
                        logger.info(f"Filtered out document types: {', '.join(sorted(filtered_doc_types))}")
                    
                    if duplicate_count > 0:
                        logger.info(f"Skipped {duplicate_count} already processed documents from previous generations")
                    
                    if not filtered_search_results:
                        logger.info(f"No relevant document types found for {grantor_name} after filtering.")
                        continue
                    
                    # Create owner-specific directory within grantor's output
                    owner_dir = grantor_output_dir / f"generation_{generation}" / grantor_name.replace(" ", "_")
                    
                    # Update target property with current MI percentage
                    grantor_target_property["Owners_MI"] = current_mi
                    
                    # Track all documents from this search to prevent future duplicates
                    for result in filtered_search_results:
                        instrument_number = result.get("instrument_number", "")
                        if instrument_number:
                            processed_documents.add(instrument_number)
                    
                    # Download and analyze PDFs
                    conveyances, updated_target_property = self.download_and_analyze_pdfs(
                        filtered_search_results, 
                        grantor_target_property, 
                        owner_dir, 
                        generation, 
                        initial_reception_number=reception_number
                    )
                    
                    if conveyances:
                        logger.info(f"Found {len(conveyances)} relevant conveyances for {grantor_name}")
                        generation_conveyances.extend(conveyances)
                        
                        # Update the grantor_target_property with the final MI from batch processing
                        grantor_target_property = updated_target_property
                        final_mi = grantor_target_property.get("Owners_MI", current_mi)
                        
                        # Update grantor's percentage to the final value from the batch
                        grantor_percentages[grantor_name] = final_mi
                        current_mi = final_mi
                        
                        logger.info(f"✅ Batch processing complete for {grantor_name}. Final MI: {current_mi:.2f}%")
                        
                        # Process each conveyance for chain of title (already chronologically ordered)
                        generation_latest_date = latest_recording_date  # Track latest date in this generation
                        
                        for conveyance in conveyances:
                            # Add to chain of title with recording date for sorting
                            self.add_conveyance_entry(conveyance, current_mi, generation, grantor_target_property)
                            
                            # Track processed documents to avoid duplicates in future generations
                            instrument_number = conveyance.get("instrument_number", "")
                            if instrument_number:
                                processed_documents.add(instrument_number)
                            
                            # Update latest recording date for next generation
                            recording_date = conveyance.get("recording_date", "")
                            if recording_date:
                                try:
                                    current_date = datetime.strptime(recording_date, "%m/%d/%Y")
                                    latest_date = datetime.strptime(generation_latest_date, "%m/%d/%Y") if generation_latest_date else datetime.min
                                    if current_date > latest_date:
                                        generation_latest_date = recording_date
                                except:
                                    pass  # Keep existing date if parsing fails
                            
                            # Track grantees for next generation if interest was conveyed
                            if conveyance.get("property_match") and conveyance.get("conveys_interest"):
                                grantees = conveyance.get("grantees", [])
                                for grantee in grantees:
                                    grantee_name = grantee.get("name", "")
                                    if grantee_name:
                                        all_grantees.add(grantee_name)
                                        
                                        # Calculate grantee's percentage
                                        interest_received = grantee.get("interest_received", "")
                                        if interest_received:
                                            grantee_percent = parse_fraction(interest_received)
                                            
                                            # Add to tracking if they have interest
                                            if grantee_percent > 0:
                                                grantor_percentages[grantee_name] = grantee_percent
                                                
                                                # Collect grantees for this generation (will be processed later)
                                                clean_grantee_name = clean_name_for_search(grantee_name)
                                                if clean_grantee_name not in processed_grantors:
                                                    # Keep track of the highest percentage if grantee appears multiple times
                                                    if clean_grantee_name not in generation_grantees or grantee_percent > generation_grantees[clean_grantee_name]:
                                                        generation_grantees[clean_grantee_name] = grantee_percent
                                                    logger.debug(f"Collecting grantee for next generation: {clean_grantee_name} ({grantee_percent:.2f}%)")
                        
                        # Update latest recording date for next generation search
                        if generation_latest_date != latest_recording_date:
                            logger.info(f"📅 Updated latest recording date: {latest_recording_date} → {generation_latest_date}")
                            latest_recording_date = generation_latest_date
                    
                    # Save search results for this grantor
                    results_file = owner_dir / f"{grantor_name.replace(' ', '_')}_search_results.json"
                    results_file.parent.mkdir(parents=True, exist_ok=True)
                    
                    search_results_data = {
                        "grantor_name": grantor_name,
                        "search_date": datetime.now().isoformat(),
                        "total_results": len(search_results),
                        "filtered_results": len(filtered_search_results),
                        "filtered_out_count": filtered_count,
                        "filtered_out_doc_types": sorted(list(filtered_doc_types)) if filtered_doc_types else [],
                        "original_results": search_results,
                        "filtered_results_data": filtered_search_results
                    }
                    
                    with open(results_file, 'w') as f:
                        json.dump(search_results_data, f, indent=2)
                
                # Process collected grantees to become next generation grantors
                logger.info(f"\n🔄 Processing grantees → next generation grantors:")
                for grantee_name, grantee_percent in generation_grantees.items():
                    if grantee_percent > 0:
                        # Double-check that we haven't already processed this person as a grantor
                        if grantee_name not in processed_grantors:
                            next_generation_grantors.append(grantee_name)
                            logger.info(f"  ✅ {grantee_name} → Next Generation Grantor ({grantee_percent:.2f}% MI)")
                        else:
                            logger.info(f"  ⏭️ {grantee_name} already processed as grantor - skipping ({grantee_percent:.2f}% MI)")
                
                # Remove duplicates from next generation grantors (just in case)
                next_generation_grantors = list(dict.fromkeys(next_generation_grantors))
                
                if generation_grantees:
                    logger.info(f"📊 Generation {generation} Summary:")
                    logger.info(f"  👥 Grantees found: {len(generation_grantees)}")
                    logger.info(f"  ➡️  Next generation grantors: {len(next_generation_grantors)}")
                else:
                    logger.info(f"❌ No grantees found in Generation {generation} - tracking will end")
                
                # Log generation results for this grantor
                generation_log = {
                    "grantor_name": initial_grantor,
                    "generation": generation,
                    "grantors_processed": grantors_to_process.copy(),
                    "conveyances_found": len(generation_conveyances),
                    "grantees_found": list(generation_grantees.keys()),
                    "grantees_with_percentages": dict(generation_grantees),
                    "next_generation_grantors": next_generation_grantors.copy(),
                    "current_percentages": grantor_percentages.copy(),
                    "latest_recording_date": latest_recording_date,
                    "total_processed_documents": len(processed_documents)
                }
                grantor_processing_log.append(generation_log)
                
                # Save generation state for this grantor
                state_file = grantor_output_dir / f"generation_{generation}_state.json"
                with open(state_file, 'w') as f:
                    json.dump(generation_log, f, indent=2)
                
                # Prepare for next generation - GRANTEES become new GRANTORS
                grantors_to_process = next_generation_grantors
                
                logger.info(f"Generation {generation} completed for {initial_grantor}:")
                logger.info(f"  📊 Conveyances found: {len(generation_conveyances)}")
                logger.info(f"  📅 Latest recording date: {latest_recording_date}")
                logger.info(f"  🗂️  Total processed documents: {len(processed_documents)}")
                logger.info(f"  👥 Grantees collected: {len(generation_grantees)}")
                logger.info(f"  ➡️  New grantors for next generation: {len(next_generation_grantors)}")
                
                if next_generation_grantors:
                    logger.info(f"🔄 Generation {generation + 1} will search for these NEW GRANTORS: {next_generation_grantors}")
                else:
                    logger.info(f"🏁 No more grantors to process for {initial_grantor}. Tracking complete.")
                    break
            
            # Export chain of title for this specific grantor
            logger.info(f"\nExporting chain of title for {initial_grantor}...")
            csv_path = self.export_chain_of_title(grantor_output_dir)
            
            # Calculate final ownership for this grantor's chain
            final_ownership = []
            gross_acreage = initial_data.get("Gross_Acreage", 0)
            for owner, percentage in grantor_percentages.items():
                if percentage > 0:
                    decimal_value = percentage / 100.0
                    estimated_nm = gross_acreage * decimal_value if gross_acreage > 0 else 0
                    final_ownership.append({
                        "Owner": owner,
                        "MI_Percentage": f"{percentage:.2f}%",
                        "Decimal": decimal_value,
                        "Gross_Acreage": gross_acreage,
                        "Estimated_NM": round(estimated_nm, 2)
                    })
            
            # Save final results for this grantor
            grantor_final_results = {
                "initial_grantor": initial_grantor,
                "initial_data": initial_data,
                "target_property": target_property,
                "final_ownership": final_ownership,
                "total_generations": generation,
                "chain_of_title_entries": len(self.chain_of_title),
                "processing_log": grantor_processing_log,
                "csv_export": str(csv_path),
                "completion_timestamp": datetime.now().isoformat()
            }
            
            grantor_final_file = grantor_output_dir / "final_mineral_tracking_results.json"
            with open(grantor_final_file, 'w') as f:
                json.dump(grantor_final_results, f, indent=2)
            
            # Store results for this grantor
            all_grantor_results[initial_grantor] = grantor_final_results
            combined_processing_log.extend(grantor_processing_log)
            
            logger.info(f"\n{'='*60}")
            logger.info(f"COMPLETED TRACKING FOR {initial_grantor}")
            logger.info(f"{'='*60}")
            logger.info(f"Total generations processed: {generation}")
            logger.info(f"Final number of owners: {len(final_ownership)}")
            logger.info(f"Chain of title entries: {len(self.chain_of_title)}")
            logger.info(f"Results saved to: {grantor_output_dir}")
            logger.info(f"CSV export: {csv_path}")
        
        # Create combined summary for all grantors
        combined_results = {
            "initial_data": initial_data,
            "target_property": target_property,
            "initial_grantors": grantor_names,
            "individual_grantor_results": all_grantor_results,
            "total_grantors_processed": len(grantor_names),
            "combined_processing_log": combined_processing_log,
            "completion_timestamp": datetime.now().isoformat()
        }
        
        combined_final_file = output_dir / "combined_final_results.json"
        with open(combined_final_file, 'w') as f:
            json.dump(combined_results, f, indent=2)
        
        logger.info(f"\n{'='*80}")
        logger.info("ALL GRANTOR TRACKING COMPLETED")
        logger.info(f"{'='*80}")
        logger.info(f"Total initial grantors processed: {len(grantor_names)}")
        logger.info(f"Individual grantor directories created: {len(grantor_names)}")
        logger.info(f"Combined results saved to: {combined_final_file}")
        
        # Print summary for each grantor
        for grantor_name, results in all_grantor_results.items():
            logger.info(f"\n{grantor_name}:")
            logger.info(f"  - Generations: {results['total_generations']}")
            logger.info(f"  - Final owners: {len(results['final_ownership'])}")
            logger.info(f"  - CSV: {results['csv_export']}")
        
        return combined_results

    def track_multiple_properties(self, properties_data: List[Dict[str, Any]], base_output_dir: Path) -> Dict[str, Any]:
        """
        Track mineral interests for multiple properties.
        
        Args:
            properties_data: List of property data objects
            base_output_dir: Base output directory for all results
            
        Returns:
            Combined tracking results for all properties
        """
        base_output_dir.mkdir(parents=True, exist_ok=True)
        
        all_property_results = {}
        combined_summary = {
            "total_properties_processed": len(properties_data),
            "individual_property_results": {},
            "completion_timestamp": datetime.now().isoformat()
        }
        
        logger.info(f"\n{'='*80}")
        logger.info(f"PROCESSING {len(properties_data)} PROPERTIES")
        logger.info(f"{'='*80}")
        
        for prop_idx, property_data in enumerate(properties_data, 1):
            property_id = f"Property_{prop_idx}"
            reception_number = property_data.get("reception_number", f"unknown_{prop_idx}")
            township = property_data.get("Township", "")
            range_val = property_data.get("Range", "")
            section = property_data.get("Section", "")
            
            property_description = f"T{township} R{range_val} S{section} (Reception: {reception_number})"
            
            logger.info(f"\n{'='*60}")
            logger.info(f"PROCESSING PROPERTY {prop_idx}/{len(properties_data)}: {property_description}")
            logger.info(f"{'='*60}")
            
            # Create property-specific output directory
            property_output_dir = base_output_dir / f"PROPERTY_{prop_idx}_{reception_number}"
            
            try:
                # Track this individual property
                property_results = self.track_mineral_interests(property_data, property_output_dir)
                
                # Add property metadata
                property_results["property_index"] = prop_idx
                property_results["property_id"] = property_id
                property_results["property_description"] = property_description
                
                all_property_results[property_id] = property_results
                
                logger.info(f"✅ Property {prop_idx} completed successfully")
                logger.info(f"   Results saved to: {property_output_dir}")
                
            except Exception as e:
                error_msg = f"Error processing property {prop_idx} ({property_description}): {str(e)}"
                logger.error(error_msg)
                
                # Save error info
                all_property_results[property_id] = {
                    "property_index": prop_idx,
                    "property_id": property_id,
                    "property_description": property_description,
                    "error": error_msg,
                    "initial_data": property_data
                }
                continue
        
        # Update combined summary
        combined_summary["individual_property_results"] = all_property_results
        combined_summary["successful_properties"] = len([r for r in all_property_results.values() if "error" not in r])
        combined_summary["failed_properties"] = len([r for r in all_property_results.values() if "error" in r])
        
        # Save combined results for all properties
        combined_results_file = base_output_dir / "ALL_PROPERTIES_combined_results.json"
        with open(combined_results_file, 'w') as f:
            json.dump(combined_summary, f, indent=2)
        
        logger.info(f"\n{'='*80}")
        logger.info("ALL PROPERTIES PROCESSING COMPLETED")
        logger.info(f"{'='*80}")
        logger.info(f"Total properties: {combined_summary['total_properties_processed']}")
        logger.info(f"Successful: {combined_summary['successful_properties']}")
        logger.info(f"Failed: {combined_summary['failed_properties']}")
        logger.info(f"Combined results saved to: {combined_results_file}")
        
        return combined_summary


def load_initial_data(input_file: Path) -> List[Dict[str, Any]]:
    """
    Load initial data from CSV or JSON file.
    
    CSV Format:
    - Column headers should match the expected field names
    - Each row represents one property to track
    
    JSON Format (backward compatibility):
    - Handles both single object and array of objects
    
    Returns:
        List of property data objects
    """
    try:
        file_extension = input_file.suffix.lower()
        
        if file_extension == '.csv':
            # Load CSV file
            data = []
            with open(input_file, 'r', encoding='utf-8') as f:
                csv_reader = csv.DictReader(f)
                
                # Expected CSV column mappings
                expected_columns = {
                    'reception_number': ['reception_number', 'Reception_Number', 'Rec_No', 'Rec. No.'],
                    'Township': ['Township', 'township', 'T'],
                    'Range': ['Range', 'range', 'R'],
                    'Section': ['Section', 'section', 'S'],
                    'aliquot': ['aliquot', 'Aliquot', 'Aliquot_Part', 'Aliquot Part'],
                    'County': ['County', 'county'],
                    'Document_Date': ['Document_Date', 'document_date', 'Date', 'Recording_Date'],
                    'Gross_Acreage': ['Gross_Acreage', 'gross_acreage', 'Gross Acreage', 'Acreage'],
                    'Owners_MI': ['Owners_MI%', 'Owners_MI', 'owners_mi', 'MI%', 'MI_Percent'],
                    'Estimated_NM': ['Estimated_NM', 'estimated_nm', 'Estimated NM', 'Net_Mineral_Acres']
                }
                
                # Get actual column headers from CSV
                csv_headers = list(csv_reader.fieldnames) if csv_reader.fieldnames else []
                logger.info(f"CSV headers found: {csv_headers}")
                
                # Create mapping from CSV headers to expected field names
                field_mapping = {}
                for expected_field, possible_names in expected_columns.items():
                    for csv_header in csv_headers:
                        if csv_header in possible_names:
                            field_mapping[csv_header] = expected_field
                            break
                
                logger.info(f"Field mapping: {field_mapping}")
                
                # Process each row
                for row_num, row in enumerate(csv_reader, 1):
                    property_data = {}
                    
                    # Map CSV columns to expected fields
                    for csv_column, value in row.items():
                        if csv_column in field_mapping:
                            expected_field = field_mapping[csv_column]
                            
                            # Clean and convert values
                            if value and str(value).strip():
                                cleaned_value = str(value).strip()
                                
                                # Special handling for numeric fields
                                if expected_field in ['Gross_Acreage', 'Owners_MI', 'Estimated_NM']:
                                    try:
                                        # Remove % sign if present and convert to float
                                        cleaned_value = cleaned_value.replace('%', '')
                                        property_data[expected_field] = float(cleaned_value)
                                    except ValueError:
                                        logger.warning(f"Row {row_num}: Could not convert '{value}' to number for field '{expected_field}'")
                                        property_data[expected_field] = 0
                                else:
                                    property_data[expected_field] = cleaned_value
                    
                    # Validate required fields
                    if 'reception_number' not in property_data:
                        logger.error(f"Row {row_num}: Missing required field 'reception_number'")
                        continue
                    
                    # Set defaults for missing fields
                    defaults = {
                        'County': 'Weld',
                        'Gross_Acreage': 640,
                        'Owners_MI': 100.0,
                        'Estimated_NM': 640
                    }
                    
                    for field, default_value in defaults.items():
                        if field not in property_data:
                            property_data[field] = default_value
                    
                    data.append(property_data)
                    logger.debug(f"Row {row_num}: {property_data}")
            
            logger.info(f"Loaded CSV data with {len(data)} properties: {input_file}")
            return data
            
        elif file_extension == '.json':
            # Load JSON file (existing functionality)
            with open(input_file, 'r') as f:
                data = json.load(f)
            
            # Handle both single object and array input
            if isinstance(data, list):
                logger.info(f"Loaded JSON data array with {len(data)} properties: {input_file}")
                return data
            else:
                logger.info(f"Loaded single JSON data object: {input_file}")
                return [data]  # Convert single object to array
        else:
            raise ValueError(f"Unsupported file format: {file_extension}. Use .csv or .json files.")
            
    except Exception as e:
        logger.error(f"Error loading {input_file}: {str(e)}")
        raise


def parse_percentage(percentage_str: str) -> float:
    """
    Parse percentage string to float.
    
    Args:
        percentage_str: String like "4.17%" or "100.00%"
        
    Returns:
        Float percentage value (e.g., 4.17 for "4.17%")
    """
    if not percentage_str or percentage_str.strip() == "":
        return 0.0
    
    try:
        # Remove % sign and convert to float
        clean_str = str(percentage_str).replace('%', '').strip()
        return float(clean_str)
    except:
        return 0.0


def get_final_ownership_from_results(combined_results: Dict[str, Any], reception_number: str, property_index: str = None) -> Dict[str, float]:
    """
    Get final ownership percentages from results to determine who actually retains ownership.
    
    Args:
        combined_results: Combined results data
        reception_number: Reception number to look up
        property_index: Property index for multiple properties with same reception number
        
    Returns:
        Dictionary mapping owner names to their final MI percentages
    """
    final_ownership = {}
    
    try:
        # Check if this is a single property result or multiple properties result
        if "individual_property_results" in combined_results:
            # Multiple properties format
            property_results = combined_results.get("individual_property_results", {})
            grantor_results = None
            
            for prop_data in property_results.values():
                initial_data = prop_data.get("initial_data", {})
                property_idx = prop_data.get("property_index")
                
                # Match by property index if provided, otherwise just by reception number
                if property_index and str(property_idx) == property_index and initial_data.get("reception_number") == reception_number:
                    grantor_results = prop_data.get("individual_grantor_results", {})
                    break
                elif not property_index and initial_data.get("reception_number") == reception_number:
                    grantor_results = prop_data.get("individual_grantor_results", {})
                    break
            
            if not grantor_results:
                return final_ownership
        else:
            # Single property format
            initial_data = combined_results.get("initial_data", {})
            if initial_data.get("reception_number") != reception_number:
                return final_ownership
            grantor_results = combined_results.get("individual_grantor_results", {})
        
        # Extract final ownership from grantor results
        for grantor_name, grantor_data in grantor_results.items():
            # Check final ownership from results
            json_final_ownership = grantor_data.get("final_ownership", [])
            for owner_data in json_final_ownership:
                owner_name = owner_data.get("Owner", "")
                mi_decimal = owner_data.get("Decimal", 0.0)
                if owner_name and mi_decimal > 0:
                    final_ownership[owner_name] = mi_decimal * 100  # Convert to percentage
            
            # Check if grantor retains any interest from processing log
            processing_log = grantor_data.get("processing_log", [])
            if processing_log:
                last_generation = processing_log[-1]
                current_percentages = last_generation.get("current_percentages", {})
                grantor_final_percentage = current_percentages.get(grantor_name, 0.0)
                if grantor_final_percentage > 0:
                    final_ownership[grantor_name] = grantor_final_percentage
    
    except Exception as e:
        logger.warning(f"Could not determine final ownership from results: {e}")
    
    return final_ownership


def extract_ownership_from_chain_files(results_dir: Path) -> List[Dict[str, Any]]:
    """
    Extract all ownership data from chain_of_title.csv files in results directory.
    
    Args:
        results_dir: Path to Stage 3 results directory
        
    Returns:
        List of ownership records
    """
    all_ownership_records = []
    
    # Find all chain of title files
    chain_files = list(results_dir.rglob("chain_of_title.csv"))
    
    if not chain_files:
        logger.warning(f"No chain_of_title.csv files found in {results_dir}")
        return []
    
    # Look for combined results files for property information
    combined_results_file = results_dir / "ALL_PROPERTIES_combined_results.json"
    if not combined_results_file.exists():
        combined_results_file = results_dir / "combined_final_results.json"
    
    # Load combined results for cross-referencing
    combined_results = {}
    if combined_results_file.exists():
        try:
            with open(combined_results_file, 'r') as f:
                combined_results = json.load(f)
        except Exception as e:
            logger.warning(f"Could not load combined results: {e}")
    
    # Process each chain of title file
    for chain_file in chain_files:
        logger.info(f"Processing chain file: {chain_file}")
        
        # Extract property info from path
        # Path format: results_dir/PROPERTY_X_RECEPTION/GRANTOR_X_NAME/chain_of_title.csv
        path_parts = chain_file.parts
        property_part = None
        for part in path_parts:
            if part.startswith("PROPERTY_") and "_" in part:
                property_part = part
                break
        
        if not property_part:
            logger.warning(f"Could not extract property info from path: {chain_file}")
            continue
        
        # Extract property index and reception number
        parts = property_part.split("_")
        if len(parts) < 3:
            logger.warning(f"Could not extract property info from: {property_part}")
            continue
        
        property_index = parts[1]  # Extract property index (1, 2, etc.)
        reception_number = parts[2]
        
        # Get property info from combined results
        property_info = {
            "reception_number": reception_number,
            "Township": "",
            "Range": "",
            "Section": "",
            "aliquot": "",
            "ownership_date": "",
            "gross_acreage": 0
        }
        
        # Try to get additional info from combined results
        if combined_results:
            # Check if this is a single property result or multiple properties result
            if "individual_property_results" in combined_results:
                # Multiple properties format - match by property index and reception number
                property_results = combined_results.get("individual_property_results", {})
                target_property_id = f"Property_{property_index}"
                
                # Find matching property by property index
                matched_property = None
                for prop_id, prop_data in property_results.items():
                    initial_data = prop_data.get("initial_data", {})
                    property_idx = prop_data.get("property_index")
                    
                    # Match by property index first, then verify reception number
                    if str(property_idx) == property_index and initial_data.get("reception_number") == reception_number:
                        matched_property = initial_data
                        break
                
                if matched_property:
                    property_info.update({
                        "Township": matched_property.get("Township", ""),
                        "Range": matched_property.get("Range", ""),
                        "Section": matched_property.get("Section", ""),
                        "aliquot": matched_property.get("aliquot", ""),
                        "ownership_date": matched_property.get("Document_Date", ""),
                        "gross_acreage": matched_property.get("Gross_Acreage", 0)
                    })
                else:
                    logger.warning(f"Could not find matching property for index {property_index}, reception {reception_number}")
            else:
                # Single property format
                initial_data = combined_results.get("initial_data", {})
                if initial_data.get("reception_number") == reception_number:
                    property_info.update({
                        "Township": initial_data.get("Township", ""),
                        "Range": initial_data.get("Range", ""),
                        "Section": initial_data.get("Section", ""),
                        "aliquot": initial_data.get("aliquot", ""),
                        "ownership_date": initial_data.get("Document_Date", ""),
                        "gross_acreage": initial_data.get("Gross_Acreage", 0)
                    })
        
        # Get final ownership from results to determine who actually retains ownership
        final_ownership_percentages = get_final_ownership_from_results(combined_results, reception_number, property_index)
        
        # Read the chain of title CSV
        try:
            with open(chain_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    # Parse MI percentages
                    mi_grantee = parse_percentage(row.get('MI Grantee', ''))
                    mi_grantor = parse_percentage(row.get('MI Grantor', ''))
                    
                    grantee = row.get('Grantee', '').strip()
                    grantor = row.get('Grantor', '').strip()
                    recording_date = row.get('Recording Date', '').strip()
                    
                    # Only include grantees with mineral interest (final owners from conveyances)
                    if grantee and mi_grantee > 0:
                        # Verify this grantee is in final ownership from results
                        if grantee in final_ownership_percentages:
                            # Use the percentage from results (more accurate) or CSV as fallback
                            final_mi_percentage = final_ownership_percentages.get(grantee, mi_grantee)
                            estimated_nma = property_info["gross_acreage"] * (final_mi_percentage / 100.0)
                            
                            record = {
                                "OGL Reception Number": row.get('Rec. No.', property_info["reception_number"]),
                                "Owner": grantee,
                                "Township": property_info["Township"],
                                "Range": property_info["Range"],
                                "Section": property_info["Section"],
                                "Aliquot": property_info["aliquot"],
                                "Ownership_Date": recording_date or property_info["ownership_date"],
                                "Gross_Acreage": property_info["gross_acreage"],
                                "Owner's MI%": f"{final_mi_percentage:.2f}%",
                                "Estimated NMA": round(estimated_nma, 2)
                            }
                            
                            all_ownership_records.append(record)
                            logger.info(f"Added final owner: {grantee} ({final_mi_percentage:.2f}%, {estimated_nma:.2f} NMA)")
                    
                    # Only include grantors if they actually retain ownership according to results
                    elif grantor and not grantee:
                        if grantor in final_ownership_percentages:
                            final_mi_percentage = final_ownership_percentages[grantor]
                            estimated_nma = property_info["gross_acreage"] * (final_mi_percentage / 100.0)
                            
                            record = {
                                "OGL Reception Number": row.get('Rec. No.', property_info["reception_number"]),
                                "Owner": grantor,
                                "Township": property_info["Township"],
                                "Range": property_info["Range"],
                                "Section": property_info["Section"],
                                "Aliquot": property_info["aliquot"],
                                "Ownership_Date": recording_date or property_info["ownership_date"],
                                "Gross_Acreage": property_info["gross_acreage"],
                                "Owner's MI%": f"{final_mi_percentage:.2f}%",
                                "Estimated NMA": round(estimated_nma, 2)
                            }
                            
                            all_ownership_records.append(record)
                            logger.info(f"Added grantor with retained interest: {grantor} ({final_mi_percentage:.2f}%, {estimated_nma:.2f} NMA)")
        
        except Exception as e:
            logger.error(f"Error reading {chain_file}: {e}")
            continue
    
    logger.info(f"Total ownership records extracted: {len(all_ownership_records)}")
    return all_ownership_records


def export_final_ownership_csv(results_dir: Path, csv_output_path: str):
    """
    Export final ownership data to CSV format.
    
    Args:
        results_dir: Path to Stage 3 results directory
        csv_output_path: Path for output CSV file
    """
    logger.info(f"Exporting final ownership to CSV: {csv_output_path}")
    
    # Extract ownership data from chain files
    ownership_records = extract_ownership_from_chain_files(results_dir)
    
    if not ownership_records:
        logger.warning("No ownership records found to export")
        return
    
    # Define CSV columns in the exact order requested
    columns = [
        "OGL Reception Number",
        "Owner",
        "Township",
        "Range", 
        "Section",
        "Aliquot",
        "Ownership_Date",
        "Gross_Acreage",
        "Owner's MI%",
        "Estimated NMA"
    ]
    
    csv_path = Path(csv_output_path)
    with open(csv_path, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=columns)
        
        # Write header
        writer.writeheader()
        
        # Write records
        for record in ownership_records:
            writer.writerow(record)
    
    logger.info(f"CSV exported successfully: {csv_path}")
    logger.info(f"Total records written: {len(ownership_records)}")
    
    # Print summary
    print(f"\n📊 Final Ownership CSV Export:")
    print(f"   Output file: {csv_path}")
    print(f"   Total records: {len(ownership_records)}")
    
    if ownership_records:
        print(f"\n   Final ownership records:")
        for i, record in enumerate(ownership_records, 1):
            mi_percentage = record["Owner's MI%"]
            print(f"     {i}. {record['Owner']} - {mi_percentage} ({record['Estimated NMA']} NMA)")
            print(f"        Property: T{record['Township']} R{record['Range']} S{record['Section']} (Reception: {record['OGL Reception Number']})")


def main():
    """Main function."""
    parser = argparse.ArgumentParser(description='Track mineral interest ownership through time')
    parser.add_argument('input_file', help='Initial ownership data file - CSV or JSON format. '
                       'CSV: Each row = one property. Required columns: reception_number, Township, Range, Section. '
                       'JSON: Single object or array of objects (backward compatibility)')
    parser.add_argument('--output-dir', '-o', default='./stage3_results', 
                       help='Output directory for results (default: ./stage3_results)')
    parser.add_argument('--export-csv', help='Export final ownership to CSV file after tracking completes (e.g., final_ownership.csv)')
    parser.add_argument('--api-key', help='Google AI API key (or set GOOGLE_AI_API_KEY env var)')
    parser.add_argument('--jsessionid', help='Weld County session ID (or set WELD_JSESSIONID env var)')
    
    args = parser.parse_args()
    
    try:
        # Load initial data (handles both CSV and JSON formats)
        properties_data = load_initial_data(Path(args.input_file))
        
        # Create tracker
        tracker = MineralInterestTracker(args.api_key, args.jsessionid)
        
        if len(properties_data) == 1:
            # Single property - use original method for backward compatibility
            print(f"\nProcessing single property...")
            results = tracker.track_mineral_interests(properties_data[0], Path(args.output_dir))
            
            print("\n" + "="*80)
            print("MINERAL INTEREST TRACKING COMPLETED")
            print("="*80)
            print(f"Property: T{properties_data[0].get('Township')} R{properties_data[0].get('Range')} S{properties_data[0].get('Section')}")
            
            # Show initial grantors
            initial_grantors = results.get('initial_grantors', [])
            print(f"Initial grantor(s) from reception {properties_data[0].get('reception_number')}: {', '.join(initial_grantors)}")
            print(f"Input file: {args.input_file}")
            
            print(f"Total grantors processed: {results['total_generations']}")
            
            # Print summary for each grantor
            print(f"\nINDIVIDUAL GRANTOR RESULTS:")
            individual_results = results.get('individual_grantor_results', {})
            for grantor_name, grantor_data in individual_results.items():
                print(f"\n📋 {grantor_name}:")
                print(f"  └── Generations processed: {grantor_data['total_generations']}")
                print(f"  └── Chain of title entries: {grantor_data['chain_of_title_entries']}")
                print(f"  └── Final owners count: {len(grantor_data['final_ownership'])}")
                print(f"  └── CSV export: {grantor_data['csv_export']}")
                
                # Print final ownership for this grantor
                print(f"  └── Final ownership:")
                for i, owner in enumerate(grantor_data['final_ownership'], 1):
                    mi_percentage = owner.get('MI_Percentage', '0%')
                    decimal_value = owner.get('Decimal', 0.0)
                    gross_acreage = owner.get('Gross_Acreage', 0)
                    estimated_nm = owner.get('Estimated_NM', 0)
                    print(f"      {i}. {owner['Owner']} - {mi_percentage} (Decimal: {decimal_value:.4f}, Estimated NM: {estimated_nm})")
            
        else:
            # Multiple properties - use new method
            print(f"\nProcessing {len(properties_data)} properties...")
            results = tracker.track_multiple_properties(properties_data, Path(args.output_dir))
            
            print("\n" + "="*80)
            print("MULTIPLE PROPERTIES TRACKING COMPLETED")
            print("="*80)
            print(f"Total properties processed: {results['total_properties_processed']}")
            print(f"Successful: {results['successful_properties']}")
            print(f"Failed: {results['failed_properties']}")
            
            # Print summary for each property
            property_results = results.get('individual_property_results', {})
            for property_id, property_data in property_results.items():
                if "error" not in property_data:
                    print(f"\n📍 {property_data.get('property_description', property_id)}:")
                    print(f"  └── Status: ✅ Success")
                    
                    individual_results = property_data.get('individual_grantor_results', {})
                    total_grantors = len(individual_results)
                    total_final_owners = sum(len(gr.get('final_ownership', [])) for gr in individual_results.values())
                    
                    print(f"  └── Total grantors: {total_grantors}")
                    print(f"  └── Total final owners: {total_final_owners}")
                    
                    # Show sample final ownership with Estimated_NM
                    for grantor_name, grantor_data in list(individual_results.items())[:1]:  # Show first grantor as example
                        print(f"  └── Sample ownership ({grantor_name}):")
                        for i, owner in enumerate(grantor_data.get('final_ownership', [])[:3], 1):  # Show first 3 owners
                            mi_percentage = owner.get('MI_Percentage', '0%')
                            decimal_value = owner.get('Decimal', 0.0)
                            gross_acreage = owner.get('Gross_Acreage', 0)
                            estimated_nm = owner.get('Estimated_NM', 0)
                            print(f"      {i}. {owner['Owner']} - {mi_percentage} (Gross: {gross_acreage}, Est. NM: {estimated_nm})")
                        if len(grantor_data.get('final_ownership', [])) > 3:
                            print(f"      ... and {len(grantor_data.get('final_ownership', [])) - 3} more owners")
                else:
                    print(f"\n📍 {property_data.get('property_description', property_id)}:")
                    print(f"  └── Status: ❌ Failed - {property_data.get('error', 'Unknown error')}")
        
        print(f"\nResults directory: {Path(args.output_dir).absolute()}")
        
        # Export final ownership to CSV if requested
        if args.export_csv:
            try:
                export_final_ownership_csv(Path(args.output_dir), args.export_csv)
            except Exception as e:
                logger.error(f"Error exporting CSV: {str(e)}")
                print(f"⚠️  Failed to export CSV: {str(e)}")
        
    except KeyboardInterrupt:
        print("\n⚠️  Process interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Error: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main() 