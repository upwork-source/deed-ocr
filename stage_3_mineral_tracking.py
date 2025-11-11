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
print(os.getenv("WELD_JSESSIONID"))

from deed_ocr.utils.weld_search import WeldCountySearcher, WeldCountySearchError
from deed_ocr.utils.list_docs import list_doc  # Import document type filter list
from deed_ocr.ocr.gemini_ocr import create_gemini_ocr_engine, GeminiOCRError
from deed_ocr.workflow import process_deed_pdf_simple
from deed_ocr.database import OwnershipDatabase  # Import database module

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
    Parse a fraction string and return as a percentage value.
    
    Args:
        fraction_str: String like "1/2", "0.25", "25%", "undivided 1/8", or plain integers like "30"
        
    Returns:
        Float representation as percentage (e.g., 30.0 for 30%)
    """
    if not fraction_str or str(fraction_str).lower() in ['none', 'null', '']:
        return 0.0
    
    # Clean the string
    clean_str = str(fraction_str).lower().strip()
    
    # Remove common prefixes/suffixes
    clean_str = re.sub(r'^(an?\s+)?(undivided\s+)?', '', clean_str)
    clean_str = re.sub(r'\s+(interest|rights?|estate)$', '', clean_str)
    
    # Handle percentage with % symbol
    if '%' in clean_str:
        try:
            return float(clean_str.replace('%', ''))  # Keep as percentage
        except:
            return 0.0
    
    # Handle decimal values (like 0.25 for 25%)
    try:
        if '/' not in clean_str and '.' in clean_str:
            value = float(clean_str)
            if value < 1:
                return value * 100.0  # Convert decimal to percentage
            else:
                return value  # Already a percentage
    except:
        pass
    
    # Handle fractions
    try:
        # Look for fraction pattern like "1/2", "3/8", etc.
        fraction_match = re.search(r'(\d+)\s*/\s*(\d+)', clean_str)
        if fraction_match:
            numerator = int(fraction_match.group(1))
            denominator = int(fraction_match.group(2))
            decimal_value = float(Fraction(numerator, denominator))
            return decimal_value * 100.0  # Convert to percentage
    except:
        pass
    
    # Handle special cases
    if 'all' in clean_str or 'entire' in clean_str or '100' in clean_str:
        return 100.0
    if 'half' in clean_str:
        return 50.0
    if 'quarter' in clean_str:
        return 25.0
    
    # Handle plain integers (like "30", "10") - FIXED
    try:
        # If it's just a number without any special formatting
        if clean_str.isdigit() or (clean_str.replace('.', '').isdigit() and clean_str.count('.') <= 1):
            value = float(clean_str)
            # Treat all plain numbers as percentage values
            return value  # "30" → 30.0%, not 0.30%
    except:
        pass
    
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
                 examiner_notes: str = "", document_type: str = "", instrument_date: str = "", **kwargs):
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
        self.document_type = document_type
        self.instrument_date = instrument_date
        
        # Additional metadata for tracking
        self.generation = kwargs.get('generation', 0)
        self.pdf_path = kwargs.get('pdf_path', '')
        self.analysis_path = kwargs.get('analysis_path', '')
        self.recording_date = kwargs.get('recording_date', '')
        self.recording_date_full = kwargs.get('recording_date_full', '')
        self.processing_order = kwargs.get('processing_order', 0)
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for CSV export aligned to target format."""
        return {
            'Grantor': self.grantor,
            'Rec. No.': self.rec_no,
            'Grantee': self.grantee,
            'Type of Instrument': self.document_type,
            'Township': self.township,
            'Range': self.range,
            'Section': self.section,
            'Aliquot': self.aliquot,
            'MI Grantee': f"{self.mi_grantee:.2f}%" if self.mi_grantee > 0 else "",
            'MI Grantor': f"{self.mi_grantor:.2f}%" if self.mi_grantor > 0 else "",
            'LLM Notes': self.examiner_notes,
            'Instrument Date': self.instrument_date,
            'Recording Date': self.recording_date,
        }


class MineralInterestTracker:
    """Tracks mineral interest ownership changes through time."""
    
    def __init__(self, api_key: Optional[str] = None, jsessionid: Optional[str] = None, regenerate_only: bool = False, output_dir: Optional[Path] = None):
        """
        Initialize the tracker.
        
        Args:
            api_key: Google AI API key
            jsessionid: Weld County session ID
            regenerate_only: If True, only regenerate final outputs using existing PDFs and analysis files
            output_dir: Output directory for results (used for saving prompts)
        """
        self.api_key = api_key or os.getenv("GOOGLE_AI_API_KEY")
        self.jsessionid = jsessionid or os.getenv("WELD_JSESSIONID")
        self.regenerate_only = regenerate_only
        self.output_dir = output_dir
        
        if not self.api_key:
            raise ValueError("Google AI API key is required. Set GOOGLE_AI_API_KEY environment variable.")
        if not self.jsessionid:
            raise ValueError("Weld County session ID is required. Set WELD_JSESSIONID environment variable.")
        
        self.searcher = WeldCountySearcher(self.jsessionid)
        # Pass output directory to OCR engine for prompt saving
        prompt_save_dir = str(output_dir) if output_dir else None
        self.ocr_engine = create_gemini_ocr_engine(self.api_key, model="gemini-2.5-flash", prompt_save_dir=prompt_save_dir)
        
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
            
            # Sort results chronologically by recording_date_full (includes time for more precision)
            def parse_date_full(date_str):
                try:
                    # Try full format first: "10/20/2022 01:15 PM"
                    return datetime.strptime(date_str, "%m/%d/%Y %I:%M %p")
                except:
                    try:
                        # Fallback to date only format: "10/20/2022"
                        return datetime.strptime(date_str, "%m/%d/%Y")
                    except:
                        return datetime.min
            
            sorted_results = sorted(results, key=lambda x: parse_date_full(x.get('recording_date_full', x.get('recording_date', ''))))
            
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
        
        if self.regenerate_only:
            logger.info(f"🔄 REGENERATE MODE: Using existing PDFs and analysis files to regenerate final outputs")
        
        logger.info(f"📊 Processing {len(search_results)} documents chronologically (by recording_date)")
        logger.info(f"🎯 Starting MI percentage: {current_mi:.2f}%")
        
        for i, result in enumerate(search_results):
            download_link = result.get('download_link')
            if not download_link:
                continue
            
            instrument_number = result.get('instrument_number', f'doc_{i}')
            recording_date = result.get('recording_date', 'Unknown')
            recording_date_full = result.get('recording_date_full', recording_date)  # Fallback to recording_date if full not available
            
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
                    if self.regenerate_only:
                        logger.warning(f"⚠️  REGENERATE MODE: PDF not found for {instrument_number}")
                    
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
                        #add recording_date_full to analysis
                        #if recording_date_full is not in the analysis, add it, and overwrite saved analysis
                        if "recording_date_full" not in analysis:
                            analysis["recording_date_full"] = recording_date_full
                            with open(analysis_path, 'w') as f:
                                json.dump(analysis, f, indent=2)
                                
                        if "instrument_number" not in analysis:
                            analysis["instrument_number"] = instrument_number
                            with open(analysis_path, 'w') as f:
                                json.dump(analysis, f, indent=2)
                else:
                    if self.regenerate_only:
                        logger.warning(f"⚠️  REGENERATE MODE: Analysis not found for {instrument_number}, skipping")
                    
                    # Analyze the PDF with current MI percentage
                    logger.info(f"🤖 Analyzing with AI: {instrument_number}, Current Owner_MI: {current_mi:.2f}%")
                    analysis = self.analyze_mineral_conveyance(downloaded_path, current_target_property, result)
                    
                    # Save LLM analysis output
                    with open(analysis_path, 'w') as f:
                        #add recording_date_full to analysis
                        analysis["recording_date_full"] = recording_date_full
                        analysis["instrument_number"] = instrument_number
                        #print(f"Recording date full for {instrument_number}: {recording_date_full}")
                        json.dump(analysis, f, indent=2)
                    logger.info(f"💾 Saved analysis: {analysis_path}")
                #print("Recording date full: ", recording_date_full)
                # Add metadata from search result
                analysis.update({
                    "instrument_number": instrument_number,
                    "search_result": result,
                    "pdf_path": downloaded_path,
                    "analysis_path": str(analysis_path),
                    "generation": generation,
                    "recording_date": recording_date,
                    "recording_date_full": recording_date_full,
                    "processing_order": i + 1,
                    "conveyance_metadata": {
                        "grantor_mi_before_conveyance": current_mi  # Capture MI before this conveyance
                    }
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
                                if final_grantor_percentage < 0:
                                    logger.warning(f"⚠️ AI calculated negative percentage ({final_grantor_percentage:.2f}%) - setting to 0%")
                                    final_grantor_percentage = 0.0
                                elif final_grantor_percentage > current_mi:
                                    logger.warning(f"⚠️ AI calculated percentage ({final_grantor_percentage:.2f}%) > current MI ({current_mi:.2f}%) - keeping current")
                                    final_grantor_percentage = current_mi
                                
                                # Update current MI for next analysis
                                old_mi = current_mi
                                current_mi = final_grantor_percentage
                                current_target_property["Owners_MI"] = current_mi
                                
                                if current_mi < 0:
                                    logger.error(f"🚨 CRITICAL: Negative MI detected! {old_mi:.2f}% → {current_mi:.2f}%")
                                else:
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
        
        # Use analysis_notes as LLM notes
        examiner_notes = conveyance.get("analysis_notes", "")
        instrument_date = conveyance.get("document_date", "")
        
        if conveyance.get("conveys_interest", False):
            # Interest is conveyed - create separate entry for each grantee
            grantees = conveyance.get("grantees", [])
            # Determine document type from analysis (prefer subtype), or search result
            doc_type = (
                conveyance.get("document_subtype")
                or conveyance.get("document_type")
                or conveyance.get("search_result", {}).get("document_type", "")
            )
            
            if grantees:
                # Determine grantor pre-conveyance percentage (for MI Grantor column)
                conveyance_metadata = conveyance.get("conveyance_metadata", {})
                pre_conveyance_mi = conveyance_metadata.get("grantor_mi_before_conveyance", current_grantor_mi)
                
                # Create separate entry for each grantee
                for grantee in grantees:
                    grantee_name = grantee.get("name", "")
                    if grantee_name:
                        # Parse individual interest received (fraction of grantor's interest)
                        interest_received = grantee.get("interest_received", "")
                        individual_grantee_percent = 0.0
                        if interest_received:
                            individual_grantee_percent = parse_fraction(interest_received)
                        
                        # Convert to percentage of total property
                        actual_grantee_percent_total = pre_conveyance_mi * (individual_grantee_percent / 100.0) if individual_grantee_percent > 0 else 0.0
                        
                        # Create entry for this specific grantee
                        entry = ChainOfTitleEntry(
                            grantor=grantor_name,
                            rec_no=instrument_number,
                            grantee=grantee_name,  # Individual grantee name
                            township=township,
                            range_val=range_val,
                            section=section,
                            aliquot=aliquot,
                            mi_grantee=actual_grantee_percent_total,  # Percentage of total property
                            mi_grantor=pre_conveyance_mi,    # Grantor MI before this conveyance
                            examiner_notes=examiner_notes,
                            document_type=doc_type,
                            instrument_date=instrument_date,
                            generation=generation,
                            pdf_path=conveyance.get("pdf_path", ""),
                            analysis_path=conveyance.get("analysis_path", ""),
                            recording_date=conveyance.get("recording_date", ""),
                            recording_date_full=conveyance.get("recording_date_full", conveyance.get("recording_date", "")),
                            processing_order=conveyance.get("processing_order", 0)
                        )
                        
                        self.chain_of_title.append(entry)
                        logger.info(
                            f"Added conveyance entry: {grantor_name} -> {grantee_name} "
                            f"(MI Grantee: {actual_grantee_percent_total:.2f}%, MI Grantor: {pre_conveyance_mi:.2f}%)"
                        )
            else:
                logger.warning(f"Conveys interest but no grantees found for {instrument_number}")
        else:
            # Interest is NOT conveyed (grantor reserves) - MI Grantor stays the same
            logger.info(f"Property matches but no interest conveyed - grantor reserves percentage: {current_grantor_mi:.2f}%")
    
    def export_chain_of_title(self, output_dir: Path):
        """Export chain of title to CSV format based on final ownership analysis."""
        # Check if final ownership analysis exists
        final_ownership_file = output_dir / "final_ownership_analysis.json"
        
        if final_ownership_file.exists():
            return self.export_chain_of_title_from_analysis(output_dir)
        else:
            # Fallback to original method if analysis doesn't exist
            return self.export_chain_of_title_original(output_dir)
    
    def export_chain_of_title_from_analysis(self, output_dir: Path):
        """Export chain of title based on final ownership analysis."""
        final_ownership_file = output_dir / "final_ownership_analysis.json"
        
        try:
            with open(final_ownership_file, 'r', encoding='utf-8') as f:
                ownership_analysis = json.load(f)
        except Exception as e:
            logger.error(f"Error reading final ownership analysis: {e}")
            return self.export_chain_of_title_original(output_dir)
        
        # Prefer the new format if available
        chain_entries = ownership_analysis.get('chain_of_title', [])
        if chain_entries:
            # Build rows directly from provided chain_of_title
            target_property = getattr(self, 'current_target_property', {})

            def _resolve_doc_meta_and_notes(rec_no: str) -> Tuple[str, str, str, str]:
                """Resolve (instrument_date, document_type, recording_date, analysis_notes) from analysis JSON by Rec. No."""
                instrument_date_local = ''
                doc_type_local = ''
                recording_date_local = ''
                notes_local = ''
                try:
                    for analysis_file in output_dir.rglob(f"**/*{rec_no}_analysis.json"):
                        with open(analysis_file, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                        instrument_date_local = data.get('document_date', '') or instrument_date_local
                        doc_type_local = data.get('document_subtype') or data.get('document_type') or doc_type_local
                        recording_date_local = (
                            data.get('recording_date_full')
                            or data.get('recording_date')
                            or recording_date_local
                        )
                        notes_local = data.get('analysis_notes', '') or notes_local
                        if instrument_date_local and doc_type_local and recording_date_local and notes_local:
                            break
                except Exception:
                    pass
                return instrument_date_local, doc_type_local, recording_date_local, notes_local

            chain_data: List[Dict[str, Any]] = []
            default_notes = ownership_analysis.get('analysis_notes', '')

            for entry in chain_entries:
                grantor = entry.get('grantor', '')
                grantee = entry.get('grantee', '')
                rec_no = entry.get('Rec. No.', '')
                mi_grantee_raw = entry.get('MI Grantee', '')
                mi_grantor_raw = entry.get('MI Grantor', '')

                # Normalize MI values and add % sign
                try:
                    mi_grantee_pct = float(str(mi_grantee_raw)) if mi_grantee_raw not in (None, '') else 0.0
                except Exception:
                    mi_grantee_pct = _normalize_percentage_to_number(mi_grantee_raw)
                try:
                    mi_grantor_pct = float(str(mi_grantor_raw)) if mi_grantor_raw not in (None, '') else 0.0
                except Exception:
                    mi_grantor_pct = _normalize_percentage_to_number(mi_grantor_raw)

                instrument_date, doc_type, recording_date, per_doc_notes = _resolve_doc_meta_and_notes(rec_no) if rec_no else ('', '', '', '')

                chain_data.append({
                    'Grantor': grantor,
                    'Rec. No.': rec_no,
                    'Grantee': grantee,
                    'Type of Instrument': doc_type,
                    'Township': target_property.get('Township', ''),
                    'Range': target_property.get('Range', ''),
                    'Section': target_property.get('Section', ''),
                    'Aliquot': target_property.get('aliquot', ''),
                    'MI Grantee': f"{mi_grantee_pct:.2f}%" if mi_grantee_pct > 0 else '',
                    'MI Grantor': f"{mi_grantor_pct:.2f}%" if mi_grantor_pct > 0 else '',
                    'LLM Notes': per_doc_notes or default_notes,
                    'Instrument Date': instrument_date,
                    'Recording Date': recording_date
                })
        else:
            # Legacy format fallback (ownership_changes)
            ownership_changes = ownership_analysis.get('ownership_changes', [])
            if not ownership_changes:
                logger.warning("No chain_of_title or ownership_changes found in final analysis")
                return self.export_chain_of_title_original(output_dir)

            # Get target property info from the tracker's initial data
            target_property = getattr(self, 'current_target_property', {})

            chain_data = []

            # Get initial reception number from the tracker if available
            initial_reception_number = getattr(self, 'initial_reception_number', '')

            # Add initial entry if we have target property info
            if target_property:
                initial_grantor = ownership_changes[0].get('grantor', '') if ownership_changes else ''
                if initial_grantor:
                    chain_data.append({
                        'Grantor': initial_grantor,
                        'Rec. No.': initial_reception_number,
                        'Grantee': '',
                        'Type of Instrument': '',
                        'Township': target_property.get('Township', ''),
                        'Range': target_property.get('Range', ''),
                        'Section': target_property.get('Section', ''),
                        'Aliquot': target_property.get('aliquot', ''),
                        'MI Grantee': '',
                        'MI Grantor': '100.00%',
                        'LLM Notes': '',
                        'Instrument Date': '',
                        'Recording Date': ''
                    })

            # Process each ownership change
            for change in ownership_changes:
                transaction_id = change.get('transaction_id', '')
                recording_date = change.get('recording_date', '')
                grantor = change.get('grantor', '')
                grantees = change.get('grantees', [])
                ownership_before = change.get('ownership_before', {})
                ownership_after = change.get('ownership_after', {})

                # Get analysis notes for this transaction
                analysis_notes = self.get_analysis_notes_for_transaction(output_dir, transaction_id)
                # Also attempt to get instrument/document date and doc type from saved analysis JSON
                instrument_date = ''
                doc_type = ''
                try:
                    for analysis_file in output_dir.rglob(f"**/*{transaction_id}_analysis.json"):
                        with open(analysis_file, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                        instrument_date = data.get('document_date', '') or instrument_date
                        # Prefer document_subtype when available
                        doc_type = data.get('document_subtype') or data.get('document_type') or doc_type
                        if instrument_date and doc_type:
                            break
                except Exception:
                    pass

                # Get grantor's percentage from ownership_before
                # The grantor name might not exactly match the keys in ownership_before
                grantor_mi_before = 0.0
                g_norm = grantor
                # First pass: exact key (case-insensitive)
                for owner_name, percentage in ownership_before.items():
                    if str(owner_name).strip().lower() == str(grantor).strip().lower():
                        grantor_mi_before = percentage
                        break
                # Second pass: loose normalized containment match
                if grantor_mi_before == 0.0 and g_norm:
                    for owner_name, percentage in ownership_before.items():
                        o_norm = grantor
                        if not o_norm:
                            continue
                        if g_norm in o_norm or o_norm in g_norm:
                            grantor_mi_before = percentage
                            break
                if grantor_mi_before == 0.0:
                    # If no match found, use the first (and likely only) entry
                    grantor_mi_before = list(ownership_before.values())[0] if ownership_before else 0.0

                # Create entries for each grantee, but only if they actually receive ownership
                for grantee in grantees:
                    # Skip grantees not found in ownership_after (they didn't actually receive ownership)
                    if grantee not in ownership_after:
                        logger.debug(f"Skipping grantee {grantee} - not found in ownership_after for transaction {transaction_id}")
                        continue

                    grantee_mi_after = ownership_after.get(grantee, 0.0)
                    grantee_mi_before = ownership_before.get(grantee, 0.0)

                    # Skip if no positive ownership after the transaction
                    if grantee_mi_after is None or grantee_mi_after <= 0:
                        logger.debug(f"Skipping grantee {grantee} - non-positive ownership_after ({grantee_mi_after}) for transaction {transaction_id}")
                        continue

                    # Skip if the grantee's ownership did not increase compared to before
                    try:
                        if float(grantee_mi_after) <= float(grantee_mi_before):
                            logger.debug(
                                f"Skipping grantee {grantee} - ownership did not increase (before: {grantee_mi_before}, after: {grantee_mi_after}) for transaction {transaction_id}"
                            )
                            continue
                    except Exception:
                        # If conversion fails, proceed conservatively (include)
                        pass

                    recording_date_only = recording_date.split(' ')[0] if isinstance(recording_date, str) and ' ' in recording_date else recording_date
                    chain_data.append({
                        'Grantor': grantor,
                        'Rec. No.': transaction_id,
                        'Type of Instrument': doc_type,
                        'Grantee': grantee,
                        'Township': target_property.get('Township', ''),
                        'Range': target_property.get('Range', ''),
                        'Section': target_property.get('Section', ''),
                        'Aliquot': target_property.get('aliquot', ''),
                        'MI Grantee': f"{grantee_mi_after:.2f}%",
                        'MI Grantor': f"{grantor_mi_before:.2f}%" if grantor_mi_before > 0 else "",
                        'LLM Notes': analysis_notes,
                        'Instrument Date': instrument_date,
                        'Recording Date': recording_date_only
                    })
        
        # Create DataFrame and sort by recording date
        df = pd.DataFrame(chain_data)
        
        if len(df) > 0:
            def parse_date_for_sort(date_str):
                try:
                    if date_str and str(date_str).strip():
                        # Try full format first: "06/30/1992 04:33 PM"
                        try:
                            return datetime.strptime(str(date_str), "%m/%d/%Y %I:%M %p")
                        except:
                            # Fallback to date only format: "06/30/1992"
                            return datetime.strptime(str(date_str), "%m/%d/%Y")
                    else:
                        return datetime.min
                except:
                    return datetime.min
            
            # Sort by recording date, then by reception number
            df['_sort_date'] = df['Recording Date'].apply(parse_date_for_sort)
            df_sorted = df.sort_values(['_sort_date', 'Rec. No.'], na_position='last')
            df_sorted = df_sorted.drop(columns=['_sort_date'])
        else:
            df_sorted = df
        
        # Export to CSV
        csv_path = output_dir / "chain_of_title.csv"
        # Reorder columns to exact target format if present
        desired_columns = [
            'Grantor', 'Rec. No.', 'Grantee', 'Type of Instrument', 'Township', 'Range',
            'Section', 'Aliquot', 'MI Grantee', 'MI Grantor', 'LLM Notes', 'Instrument Date', 'Recording Date'
        ]
        available_columns = [c for c in desired_columns if c in df_sorted.columns]
        # Include any extra columns at the end to avoid data loss
        remaining_columns = [c for c in df_sorted.columns if c not in available_columns]
        df_sorted[available_columns + remaining_columns].to_csv(csv_path, index=False)
        logger.info(f"📊 Chain of title exported to CSV based on final ownership analysis: {csv_path}")
        
        return csv_path

    def _resolve_document_type_for_transaction(self, output_dir: Path, transaction_id: str) -> str:
        """Find document_type for a given transaction id by scanning analysis files under this output directory."""
        try:
            # Search all analyses for the transaction
            for analysis_file in output_dir.rglob(f"**/*{transaction_id}_analysis.json"):
                with open(analysis_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                # Prefer explicit document_type
                doc_type = data.get('document_type')
                if not doc_type:
                    # Fallback to search_result.document_type
                    doc_type = (data.get('search_result') or {}).get('document_type')
                if doc_type:
                    return str(doc_type)
        except Exception:
            pass
        return ""
    
    def get_analysis_notes_for_transaction(self, output_dir: Path, transaction_id: str) -> str:
        """Get analysis notes for a specific transaction ID from the individual analysis files."""
        analysis_file = output_dir / "generation_1" / "CARLSON_WM_ALBION" / "llm_analysis" / f"{transaction_id}_analysis.json"
        
        if not analysis_file.exists():
            # Try to find it in any subdirectory
            for analysis_file in output_dir.rglob(f"**/*{transaction_id}_analysis.json"):
                break
            else:
                return ""
        
        try:
            with open(analysis_file, 'r', encoding='utf-8') as f:
                analysis_data = json.load(f)
            return analysis_data.get('analysis_notes', '')
        except Exception as e:
            logger.warning(f"Could not read analysis notes for transaction {transaction_id}: {e}")
            return ""
    
    def export_chain_of_title_original(self, output_dir: Path):
        """Export chain of title to CSV format, sorted chronologically (original method)."""
        # Create DataFrames
        chain_data = [entry.to_dict() for entry in self.chain_of_title]
        df = pd.DataFrame(chain_data)
        
        if len(df) > 0:
            # Convert recording date to datetime for proper sorting (use full datetime when available)
            def parse_date_for_sort(date_str):
                try:
                    if date_str and str(date_str).strip():
                        # Try full format first: "10/20/2022 01:15 PM"
                        try:
                            return datetime.strptime(str(date_str), "%m/%d/%Y %I:%M %p")
                        except:
                            # Fallback to date only format: "10/20/2022"
                            return datetime.strptime(str(date_str), "%m/%d/%Y")
                    else:
                        return datetime.min
                except:
                    return datetime.min
            
            # Create a temporary column with the best available date format for sorting
            df['_sort_date'] = df['Recording Date'].apply(parse_date_for_sort)
            
            # Sort chronologically by recording date, then by reception number
            df_sorted = df.sort_values(['_sort_date', 'Rec. No.'], na_position='last')
            
            # Remove the temporary sort column
            df_sorted = df_sorted.drop(columns=['_sort_date'])
        else:
            df_sorted = df
        
        # Export to CSV
        csv_path = output_dir / "chain_of_title.csv"
        # Reorder to exact target format when columns exist
        desired_columns = [
            'Grantor', 'Rec. No.', 'Grantee', 'Type of Instrument', 'Township', 'Range',
            'Section', 'Aliquot', 'MI Grantee', 'MI Grantor', 'LLM Notes', 'Instrument Date', 'Recording Date'
        ]
        available_columns = [c for c in desired_columns if c in df_sorted.columns]
        remaining_columns = [c for c in df_sorted.columns if c not in available_columns]
        df_sorted[available_columns + remaining_columns].to_csv(csv_path, index=False)
        logger.info(f"📊 Chain of title exported to CSV (chronologically sorted): {csv_path}")
        
        return csv_path
    
    def search_by_reception_number(self, reception_number: str) -> Tuple[List[str], Optional[str]]:
        """
        Search for a document by reception number and extract grantor names and recording date.
        
        Args:
            reception_number: Reception/instrument number to search for
            
        Returns:
            Tuple of (List of grantor names, recording_date_full or recording_date)
        """
        try:
            logger.info(f"Searching for reception number: {reception_number}")
            
            search_params = {
                "field_DocumentNumberID": reception_number
            }
            
            results = self.searcher.search(search_params, fetch_detailed_grantees=True)
            
            if not results:
                logger.warning(f"No results found for reception number: {reception_number}")
                return [], None
            
            # Extract all unique grantor names and recording date
            grantor_names = set()
            recording_date = None
            
            for result in results:
                # Extract grantor names
                grantors = result.get('grantors', [])
                for grantor in grantors:
                    if grantor and grantor.strip():
                        grantor_names.add(grantor.strip())
                
                # Get recording date from the first result (prefer full date with time)
                if not recording_date:
                    recording_date = result.get('recording_date_full') or result.get('recording_date')
            
            grantor_list = list(grantor_names)
            logger.info(f"Found {len(grantor_list)} grantor(s) for reception {reception_number}: {grantor_list}")
            if recording_date:
                logger.info(f"📅 Recording date for reception {reception_number}: {recording_date}")
            
            return grantor_list, recording_date
            
        except Exception as e:
            logger.error(f"Error searching for reception number {reception_number}: {str(e)}")
            return [], None
    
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
        
        # Step 1: Get actual grantor names and recording date from reception number
        reception_number = initial_data.get("reception_number")
        if not reception_number:
            raise ValueError("reception_number is required in initial data")
        
        logger.info(f"Step 1: Looking up grantor names for reception number: {reception_number}")
        grantor_names, reception_recording_date = self.search_by_reception_number(reception_number)
        if not grantor_names:
            raise ValueError(f"No grantor names found for reception number: {reception_number}")
        
        logger.info(f"Found initial grantors: {grantor_names}")
        
        # Use the recording date from Weld County if Document_Date is not provided in CSV
        document_date = initial_data.get("Document_Date")
        if not document_date and reception_recording_date:
            document_date = reception_recording_date
            initial_data["Document_Date"] = document_date  # Update initial_data with fetched date
            logger.info(f"📅 Document_Date not provided in CSV - using recording date from Weld County: {document_date}")
        elif document_date:
            logger.info(f"📅 Using Document_Date from CSV: {document_date}")
        else:
            logger.warning(f"⚠️  No Document_Date available - will search ALL historical records (no date filter)")
        
        # Initialize target property for analysis (shared across all grantors)
        target_property = {
            "Township": initial_data.get("Township"),
            "Range": initial_data.get("Range"),
            "Section": initial_data.get("Section"),
            "aliquot": initial_data.get("aliquot"),
            "County": initial_data.get("County")
        }
        
        # Store target property and initial reception number for use in export methods
        self.current_target_property = target_property
        self.initial_reception_number = reception_number
        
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
                
                # Use consistent start date for ALL grantors in this generation
                generation_start_date = latest_recording_date
                generation_latest_date = latest_recording_date  # Track latest date found in this generation
                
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
                    start_date = generation_start_date  # Use consistent date for all grantors in this generation
                    
                    # Extract just the date part for search API (MM/DD/YYYY format)
                    # start_date might be in full datetime format from recording_date_full
                    if start_date:
                        try:
                            # Try parsing as full datetime first
                            if " " in start_date and ("AM" in start_date or "PM" in start_date):
                                date_obj = datetime.strptime(start_date, "%m/%d/%Y %I:%M %p")
                                start_date = date_obj.strftime("%m/%d/%Y")
                            # Try YYYY-MM-DD format
                            elif "-" in start_date:
                                date_obj = datetime.strptime(start_date, "%Y-%m-%d")
                                start_date = date_obj.strftime("%m/%d/%Y")
                            # If already in MM/DD/YYYY format, keep as is
                        except:
                            pass  # Keep original format if parsing fails
                    
                    logger.info(f"🔍 Searching from date: {start_date} (Generation {generation})")
                    
                    # Search for records (API expects MM/DD/YYYY format for start_date)
                    # Note: Results will be sorted by recording_date_full for better chronological precision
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
                        for conveyance in conveyances:
                            # Add to chain of title with recording date for sorting
                            self.add_conveyance_entry(conveyance, current_mi, generation, grantor_target_property)
                            
                            # Track processed documents to avoid duplicates in future generations
                            instrument_number = conveyance.get("instrument_number", "")
                            if instrument_number:
                                processed_documents.add(instrument_number)
                            
                            # Update generation's latest recording date (use full datetime for better precision)
                            recording_date_full = conveyance.get("recording_date_full", "")
                            recording_date = conveyance.get("recording_date", "")
                            
                            # Use the most accurate date available
                            best_date_str = recording_date_full if recording_date_full else recording_date
                            
                            if best_date_str:
                                try:
                                    # Parse current conveyance date with full datetime if available
                                    try:
                                        current_date = datetime.strptime(best_date_str, "%m/%d/%Y %I:%M %p")
                                    except:
                                        current_date = datetime.strptime(best_date_str, "%m/%d/%Y")
                                    
                                    # Parse generation latest date (could be in either format)
                                    if generation_latest_date:
                                        try:
                                            latest_date = datetime.strptime(generation_latest_date, "%m/%d/%Y %I:%M %p")
                                        except:
                                            try:
                                                latest_date = datetime.strptime(generation_latest_date, "%m/%d/%Y")
                                            except:
                                                latest_date = datetime.min
                                    else:
                                        latest_date = datetime.min
                                    
                                    if current_date > latest_date:
                                        generation_latest_date = best_date_str
                                except:
                                    pass  # Keep existing date if parsing fails
                            
                            # Track grantees for next generation if interest was conveyed
                            if conveyance.get("property_match") and conveyance.get("conveys_interest"):
                                # Get the MI percentage that this grantor had BEFORE this specific conveyance
                                conveyance_metadata = conveyance.get("conveyance_metadata", {})
                                pre_conveyance_mi = conveyance_metadata.get("grantor_mi_before_conveyance", current_mi)
                                
                                grantees = conveyance.get("grantees", [])
                                for grantee in grantees:
                                    grantee_name = grantee.get("name", "")
                                    if grantee_name:
                                        all_grantees.add(grantee_name)
                                        
                                        # Calculate grantee's percentage
                                        interest_received = grantee.get("interest_received", "")
                                        if interest_received:
                                            grantee_percent_of_conveyance = parse_fraction(interest_received)
                                            
                                            # Calculate actual percentage of total property
                                            if grantee_percent_of_conveyance > 0:
                                                # Calculate based on the original grantor's MI before this conveyance
                                                actual_grantee_percent = pre_conveyance_mi * (grantee_percent_of_conveyance / 100.0)
                                                
                                                # Add to final ownership tracking
                                                grantor_percentages[grantee_name] = actual_grantee_percent
                                                
                                                # Collect grantees for this generation (will be processed later)
                                                clean_grantee_name = clean_name_for_search(grantee_name)
                                                if clean_grantee_name not in processed_grantors:
                                                    # Keep track of the highest percentage if grantee appears multiple times
                                                    if clean_grantee_name not in generation_grantees or actual_grantee_percent > generation_grantees[clean_grantee_name]:
                                                        generation_grantees[clean_grantee_name] = actual_grantee_percent
                                                    logger.debug(f"Collecting grantee for next generation: {clean_grantee_name} ({actual_grantee_percent:.2f}%)")
                                                
                                                logger.info(f"  📊 Added final owner: {grantee_name} ({actual_grantee_percent:.2f}% of total property)")
                    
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
                
                # Update latest recording date for next generation search (after all grantors processed)
                if generation_latest_date != latest_recording_date:
                    logger.info(f"📅 Updated latest recording date: {latest_recording_date} → {generation_latest_date}")
                    latest_recording_date = generation_latest_date
                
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
            
            # Generate AI-based final ownership analysis
            logger.info(f"\nGenerating AI-based final ownership analysis for {initial_grantor}...")
            ai_ownership_analysis = self.generate_final_ownership_analysis(
                grantor_output_dir=grantor_output_dir,
                target_property=target_property,
                initial_ownership=initial_data.get("Owners_MI", 100.0)
            )
            
            # Export chain of title for this specific grantor (after generating final ownership analysis)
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
                "ai_ownership_analysis": ai_ownership_analysis,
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

    def collect_and_sort_valid_analyses(self, grantor_output_dir: Path) -> List[Dict[str, Any]]:
        """
        Collect all valid analysis JSON files (property_match=true and conveys_interest=true) 
        and sort them chronologically by recording_date.
        
        Args:
            grantor_output_dir: Path to the grantor's output directory containing all generations
            
        Returns:
            List of valid analysis dictionaries sorted chronologically
        """
        valid_analyses = []
        
        # Find all analysis JSON files in the grantor directory
        analysis_files = list(grantor_output_dir.rglob("**/llm_analysis/*_analysis.json"))
        
        logger.info(f"Found {len(analysis_files)} analysis files for chronological sorting")
        
        for analysis_file in analysis_files:
            try:
                with open(analysis_file, 'r', encoding='utf-8') as f:
                    analysis_data = json.load(f)
                
                # Check if this is a valid analysis (property_match=true and conveys_interest=true)
                property_match = analysis_data.get('property_match', False)
                #conveys_interest = analysis_data.get('conveys_interest', False)
                
                if property_match:
                    # Add metadata for sorting
                    analysis_data['_source_file'] = str(analysis_file)
                    
                    # Extract recording date for sorting
                    recording_date = analysis_data.get('recording_date_full', None) or analysis_data.get('recording_date', '')
                    analysis_data['_sort_date'] = recording_date
                    
                    valid_analyses.append(analysis_data)
                    logger.debug(f"Valid analysis found: {analysis_file.name} (date: {recording_date})")
                
            except Exception as e:
                logger.warning(f"Error reading analysis file {analysis_file}: {e}")
                continue
        
        # Sort chronologically by recording date
        def parse_date_for_sort(date_str):
            """Parse date string for sorting, handling different formats."""
            from datetime import datetime
            try:
                if date_str and str(date_str).strip():
                    # Try different date formats
                    #handle format 09/23/1946 12:00 AM
                    for fmt in ["%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y %I:%M %p"]:
                        try:
                            return datetime.strptime(str(date_str), fmt)
                        except ValueError:
                            continue
                    # If no format works, try parsing ISO format
                    try:
                        return datetime.fromisoformat(str(date_str).replace('Z', '+00:00'))
                    except:
                        pass
                return datetime.min
            except:
                return datetime.min
        
        # Sort by recording date
        valid_analyses.sort(key=lambda x: parse_date_for_sort(x.get('recording_date', '')))
        
        logger.info(f"Collected and sorted {len(valid_analyses)} valid analyses chronologically")
        
        if valid_analyses:
            logger.info(f"Date range: {valid_analyses[0].get('recording_date', 'N/A')} to {valid_analyses[-1].get('recording_date', 'N/A')}")
        
        return valid_analyses

    def generate_final_ownership_analysis(self, grantor_output_dir: Path, target_property: Dict[str, Any], initial_ownership: float = 100.0) -> Dict[str, Any]:
        """
        Generate final ownership analysis using AI to process all valid conveyances chronologically.
        
        Args:
            grantor_output_dir: Path to the grantor's output directory
            target_property: Target property information
            initial_ownership: Initial ownership percentage (default: 100.0%)
            
        Returns:
            Dictionary containing final ownership analysis
        """
        try:
            # Collect and sort valid analyses chronologically
            valid_analyses = self.collect_and_sort_valid_analyses(grantor_output_dir)
            
            if not valid_analyses:
                logger.warning("No valid analyses found for final ownership calculation")
                return {
                    "error": "No valid conveyances found",
                    "final_ownership_percentages": {},
                    "analysis_confidence": "low"
                }
            
            logger.info(f"Processing {len(valid_analyses)} valid conveyances for final ownership analysis")
            
            # final_ownership_result_2 = self.ocr_engine.deduce_final_ownership_csv(
            #     valid_analyses=valid_analyses,
            #     target_property=target_property,
            #     initial_ownership=initial_ownership
            # )
            
            # final_ownership_file_2 = grantor_output_dir / "final_ownership_analysis_csv.json"
            # with open(final_ownership_file_2, 'w', encoding='utf-8') as f:
            #     json.dump(final_ownership_result_2, f, indent=2, ensure_ascii=False)
            
            #check if there is a final_ownership_analysis.json file in the grantor_output_dir
            final_ownership_file = grantor_output_dir / "final_ownership_analysis.json"
            if final_ownership_file.exists():
                logger.info(f"Final ownership analysis already exists: {final_ownership_file}")
                #open the file and print the final_ownership
                with open(final_ownership_file, 'r') as f:
                    final_ownership_result = json.load(f)
                    
                #Log the Summary of the final ownership analysis
                logger.info(f"Final ownership analysis summary: {final_ownership_result}")
                
                return final_ownership_result
            
            # Use Gemini AI to deduce final ownership
            final_ownership_result = self.ocr_engine.deduce_final_ownership_csv(
                valid_analyses=valid_analyses,
                target_property=target_property,
                initial_ownership=initial_ownership
            )
            
            
            # Save the final ownership analysis
            final_ownership_file = grantor_output_dir / "final_ownership_analysis.json"
            with open(final_ownership_file, 'w', encoding='utf-8') as f:
                json.dump(final_ownership_result, f, indent=2, ensure_ascii=False)
            
            
            logger.info(f"Final ownership analysis saved to: {final_ownership_file}")
            
            # Log summary of results
            if 'final_ownership' in final_ownership_result:
                ownership_data = final_ownership_result['final_ownership']
                try:
                    # Handle both dict and list shapes
                    if isinstance(ownership_data, dict):
                        logger.info(f"Final ownership calculated for {len(ownership_data)} owners:")
                        for owner, percentage in ownership_data.items():
                            logger.info(f"  - {owner}: {percentage}%")
                    elif isinstance(ownership_data, list):
                        logger.info(f"Final ownership calculated for {len(ownership_data)} owners:")
                        for entry in ownership_data:
                            name = entry.get('name') or entry.get('owner') or 'Unknown'
                            pct_raw = entry.get('final_percentage', entry.get('percentage', 0))
                            pct = _normalize_percentage_to_number(pct_raw)
                            logger.info(f"  - {name}: {pct}%")
                    else:
                        logger.info("Final ownership present but in unexpected format")
                except Exception:
                    # Logging shouldn't break the main flow
                    logger.debug("Could not log final ownership details due to unexpected structure")
            
            return final_ownership_result
            
        except Exception as e:
            logger.error(f"Error generating final ownership analysis: {e}")
            return {
                "error": str(e),
                "final_ownership_percentages": {},
                "analysis_confidence": "low"
            }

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
                # Update the tracker's output directory for this property
                self.output_dir = property_output_dir
                prompt_save_dir = str(property_output_dir)
                self.ocr_engine = create_gemini_ocr_engine(self.api_key, model="gemini-2.5-flash", prompt_save_dir=prompt_save_dir)
                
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
                    'reception_number': ['reception_number', 'Rec_No', 'Rec. No.','Document_Name'],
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
                #if Owners_MI is not in the field_mapping, add it with the value 100.0
                if 'Owners_MI' not in field_mapping:
                    field_mapping['Owners_MI'] = 'Owners_MI'
                    field_mapping['Owners_MI'] = 100.0
                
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
                    #clean reception_number remove "-" and " "
                    if 'reception_number' in property_data:
                        property_data['reception_number'] = property_data['reception_number'].replace('-1', '').replace(' ', '')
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


def _normalize_percentage_to_number(value: Any) -> float:
    """
    Normalize an input value that may be like "50%", 50, or 0.5 into a numeric percent (0-100).
    """
    try:
        if value is None:
            return 0.0
        if isinstance(value, (int, float)):
            # If it looks like a decimal (<=1), treat as fraction → percent
            return float(value) * 100.0 if 0.0 <= float(value) <= 1.0 else float(value)
        s = str(value).strip()
        if s.endswith('%'):
            return float(s[:-1])
        # plain number in string
        num = float(s)
        return num * 100.0 if 0.0 <= num <= 1.0 else num
    except Exception:
        return 0.0


def extract_ownership_from_final_ownership_analysis(results_dir: Path) -> List[Dict[str, Any]]:
    """
    Extract ownership records directly from final_ownership_analysis.json files, mapping fields as requested:
    - OGL Reception Number: transaction_id
    - Owner: name
    - Township/Range/Section/Aliquot: from initial target property
    - Ownership_Date: recording_date for the transaction_id
    - Gross_Acreage: from initial data
    - Owner's MI%: final_percentage
    - Estimated NMA: Gross_Acreage * final_percentage
    """
    all_records: List[Dict[str, Any]] = []

    # Try to load combined results (multiple or single properties) for property context
    combined_results_file = results_dir / "ALL_PROPERTIES_combined_results.json"
    if not combined_results_file.exists():
        combined_results_file = results_dir / "combined_final_results.json"
    combined_results: Dict[str, Any] = {}
    if combined_results_file.exists():
        try:
            with open(combined_results_file, 'r', encoding='utf-8') as f:
                combined_results = json.load(f)
        except Exception as e:
            logger.warning(f"Could not load combined results for property context: {e}")

    # Find all final_ownership_analysis.json files under results_dir
    analysis_files = list(results_dir.rglob("final_ownership_analysis.json"))
    if not analysis_files:
        return []

    def _derive_property_info_from_context(file_path: Path) -> Dict[str, Any]:
        # Defaults
        info = {
            "Township": "",
            "Range": "",
            "Section": "",
            "aliquot": "",
            "Gross_Acreage": 0,
        }

        # Prefer nearby final_mineral_tracking_results.json which contains initial_data
        try:
            grantor_dir = file_path.parent
            grantor_results_file = grantor_dir / "final_mineral_tracking_results.json"
            if grantor_results_file.exists():
                with open(grantor_results_file, 'r', encoding='utf-8') as f:
                    gr = json.load(f)
                initial_data = gr.get("initial_data", {})
                info.update({
                    "Township": initial_data.get("Township", ""),
                    "Range": initial_data.get("Range", ""),
                    "Section": initial_data.get("Section", ""),
                    "aliquot": initial_data.get("aliquot", ""),
                    "Gross_Acreage": initial_data.get("Gross_Acreage", 0) or 0,
                })
                return info
        except Exception as e:
            logger.debug(f"Context read near {file_path} failed: {e}")

        # Fallback: derive from combined_results by locating PROPERTY_... in path
        try:
            parts = list(file_path.parts)
            prop_part = next((p for p in parts if p.startswith("PROPERTY_") and "_" in p), None)
            reception_number = None
            property_index = None
            if prop_part:
                segs = prop_part.split("_")
                if len(segs) >= 3:
                    property_index = segs[1]
                    reception_number = segs[2]

            if combined_results:
                if "individual_property_results" in combined_results:
                    # Multi-property
                    for pr in combined_results.get("individual_property_results", {}).values():
                        init = pr.get("initial_data", {})
                        idx = pr.get("property_index")
                        if ((property_index and str(idx) == str(property_index)) or not property_index) and (
                            not reception_number or init.get("reception_number") == reception_number
                        ):
                            info.update({
                                "Township": init.get("Township", ""),
                                "Range": init.get("Range", ""),
                                "Section": init.get("Section", ""),
                                "aliquot": init.get("aliquot", ""),
                                "Gross_Acreage": init.get("Gross_Acreage", 0) or 0,
                            })
                            return info
                else:
                    # Single property
                    init = combined_results.get("initial_data", {})
                    info.update({
                        "Township": init.get("Township", ""),
                        "Range": init.get("Range", ""),
                        "Section": init.get("Section", ""),
                        "aliquot": init.get("aliquot", ""),
                        "Gross_Acreage": init.get("Gross_Acreage", 0) or 0,
                    })
                    return info
        except Exception as e:
            logger.debug(f"Combined results lookup failed for {file_path}: {e}")

        return info

    def _lookup_recording_date_for_rec(base_dir: Path, near_path: Path, rec_no: str) -> str:
        """Find recording date for a given reception number by scanning *_analysis.json files nearby first, then globally."""
        if not rec_no:
            return ""
        # Prefer searching close to the analysis file for performance
        try:
            for analysis_file in near_path.parent.rglob(f"**/*{rec_no}_analysis.json"):
                try:
                    with open(analysis_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    return data.get('recording_date_full') or data.get('recording_date') or ""
                except Exception:
                    continue
        except Exception:
            pass
        # Fallback to global search within results_dir
        try:
            for analysis_file in base_dir.rglob(f"**/*{rec_no}_analysis.json"):
                try:
                    with open(analysis_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    return data.get('recording_date_full') or data.get('recording_date') or ""
                except Exception:
                    continue
        except Exception:
            pass
        return ""

    for analysis_path in analysis_files:
        try:
            with open(analysis_path, 'r', encoding='utf-8') as f:
                analysis_data = json.load(f)
        except Exception as e:
            logger.warning(f"Skipping unreadable {analysis_path}: {e}")
            continue

        property_info = _derive_property_info_from_context(analysis_path)

        # Build a quick index Rec. No. -> recording_date using chain_of_title (if present) or by scanning analysis JSONs
        rec_to_date: Dict[str, str] = {}
        chain = analysis_data.get("chain_of_title", []) or []
        for ch in chain:
            rec_no = str(ch.get("Rec. No.", ""))
            if not rec_no or rec_no in rec_to_date:
                continue
            # Try to resolve date by locating the corresponding analysis json
            resolved_date = _lookup_recording_date_for_rec(results_dir, analysis_path, rec_no)
            rec_to_date[rec_no] = resolved_date

        # Build records from final_ownership
        for owner in analysis_data.get("final_ownership", []) or []:
            name = owner.get("name", "")
            # New format may provide 'Rec. No.' instead of 'transaction_id'
            rec_no = str(owner.get("Rec. No.", "") or owner.get("transaction_id", ""))
            final_percentage_raw = owner.get("final_percentage", 0)
            final_pct = _normalize_percentage_to_number(final_percentage_raw)
            gross_acreage = property_info.get("Gross_Acreage", 0) or 0
            est_nma = (gross_acreage or 0) * (final_pct / 100.0)
            ownership_date = rec_to_date.get(rec_no) if rec_no else ""
            if not ownership_date and rec_no:
                ownership_date = _lookup_recording_date_for_rec(results_dir, analysis_path, rec_no)

            record = {
                "OGL Reception Number": rec_no,
                "Owner": name,
                "Township": property_info.get("Township", ""),
                "Range": property_info.get("Range", ""),
                "Section": property_info.get("Section", ""),
                "Aliquot": property_info.get("aliquot", ""),
                "Ownership_Date": ownership_date,
                "Gross_Acreage": gross_acreage,
                "Owner's MI%": f"{final_pct:.2f}%",
                "Estimated NMA": round(est_nma, 2),
            }

            all_records.append(record)

    logger.info(f"Extracted {len(all_records)} ownership records from final_ownership_analysis.json files")
    return all_records


def extract_fallback_initial_records(results_dir: Path) -> List[Dict[str, Any]]:
    """
    Fallback when no final_ownership_analysis.json records are found:
    Build records from initial grantor data per grantor using final_mineral_tracking_results.json.
    Fields:
    - OGL Reception Number: initial_data.reception_number
    - Owner: initial_grantor
    - Township/Range/Section/Aliquot: from initial_data
    - Ownership_Date: initial_data.Document_Date
    - Gross_Acreage: initial_data.Gross_Acreage
    - Owner's MI%: initial_data.Owners_MI (normalized to percent)
    - Estimated NMA: Gross_Acreage * Owners_MI
    """
    records: List[Dict[str, Any]] = []
    result_files = list(results_dir.rglob("final_mineral_tracking_results.json"))
    if not result_files:
        return records

    for rf in result_files:
        try:
            with open(rf, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            logger.warning(f"Skipping unreadable fallback source {rf}: {e}")
            continue

        initial_grantor = data.get("initial_grantor", "")
        initial_data = data.get("initial_data", {})

        reception = initial_data.get("reception_number", "")
        township = initial_data.get("Township", "")
        range_val = initial_data.get("Range", "")
        section = initial_data.get("Section", "")
        aliquot = initial_data.get("aliquot", "")
        gross_acreage = initial_data.get("Gross_Acreage", 0) or 0
        ownership_date = initial_data.get("Document_Date", "")
        owners_mi_raw = initial_data.get("Owners_MI", 100.0)
        owners_mi_pct = _normalize_percentage_to_number(owners_mi_raw)
        est_nma = gross_acreage * (owners_mi_pct / 100.0)

        record = {
            "OGL Reception Number": str(reception),
            "Owner": initial_grantor,
            "Township": township,
            "Range": range_val,
            "Section": section,
            "Aliquot": aliquot,
            "Ownership_Date": ownership_date,
            "Gross_Acreage": gross_acreage,
            "Owner's MI%": f"{owners_mi_pct:.2f}%",
            "Estimated NMA": round(est_nma, 2),
        }

        records.append(record)

    logger.info(f"Fallback: Extracted {len(records)} initial records from final_mineral_tracking_results.json files")
    return records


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
        
        # Extract property info from path - handle both formats
        path_parts = chain_file.parts
        property_part = None
        property_index = None
        reception_number = None
        
        # Try to find PROPERTY_ format first (multiple properties)
        for part in path_parts:
            if part.startswith("PROPERTY_") and "_" in part:
                property_part = part
                break
        
        if property_part:
            # Multiple properties format: PROPERTY_X_RECEPTION/GRANTOR_X_NAME/chain_of_title.csv
            parts = property_part.split("_")
            if len(parts) >= 3:
                property_index = parts[1]  # Extract property index (1, 2, etc.)
                reception_number = parts[2]
            else:
                logger.warning(f"Could not extract property info from: {property_part}")
                continue
        else:
            # Single property format: GRANTOR_X_NAME/chain_of_title.csv
            # Get property info from combined results
            if combined_results and "initial_data" in combined_results:
                initial_data = combined_results.get("initial_data", {})
                reception_number = initial_data.get("reception_number")
                property_index = "1"  # Default to 1 for single property
                logger.info(f"Single property format detected. Reception number: {reception_number}")
            else:
                logger.warning(f"Could not extract property info from path and no combined results found: {chain_file}")
                continue
        
        if not reception_number:
            logger.warning(f"Could not determine reception number for: {chain_file}")
            continue
        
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
    
    # Try final_ownership_analysis.json first
    ownership_records = extract_ownership_from_final_ownership_analysis(results_dir)
    if not ownership_records:
        # Fallback to initial data grantors (NOT chain_of_title)
        logger.info("No final_ownership_analysis.json records found. Using initial grantor data as fallback.")
        ownership_records = extract_fallback_initial_records(results_dir)
        if not ownership_records:
            logger.warning("No fallback initial records found. Final ownership CSV will not be generated.")
            return
    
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
    parser.add_argument('--regenerate-only', action='store_true', 
                       help='Only regenerate final outputs using existing PDFs and analysis files. '
                            'Skip downloading new PDFs or running AI analysis if files already exist.')
    parser.add_argument('--use-database', action='store_true',
                       help='Enable ownership database tracking. Syncs results to database after processing.')
    parser.add_argument('--db-dir', default='./ownership_database',
                       help='Database directory for ownership tracking (default: ./ownership_database)')
    
    args = parser.parse_args()
    
    try:
        # Load initial data (handles both CSV and JSON formats)
        properties_data = load_initial_data(Path(args.input_file))
        
        # Create tracker with regenerate flag and output directory
        output_path = Path(args.output_dir)
        tracker = MineralInterestTracker(args.api_key, args.jsessionid, args.regenerate_only, output_path)
        
        if args.regenerate_only:
            print(f"\n🔄 REGENERATE MODE: Using existing files to regenerate final outputs")
            print(f"   - Will skip downloading if PDFs exist")
            print(f"   - Will skip AI analysis if analysis JSONs exist")
            print(f"   - Will regenerate all final outputs (chain of title, results, CSV)")
        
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
            
            print(f"Total grantors processed: {results['total_grantors_processed']}")
            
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
        
        # Sync to ownership database if requested
        if args.use_database:
            try:
                print(f"\n{'='*80}")
                print(f"SYNCING TO OWNERSHIP DATABASE")
                print(f"{'='*80}")
                db = OwnershipDatabase(args.db_dir)
                
                # Get all grantor result directories to sync
                output_path = Path(args.output_dir)
                grantor_dirs = []
                
                # Find all GRANTOR_* directories
                for item in output_path.glob("GRANTOR_*"):
                    if item.is_dir():
                        grantor_dirs.append(item)
                
                # If no GRANTOR directories, look for PROPERTY_* directories (multi-property mode)
                if not grantor_dirs:
                    for property_dir in output_path.glob("PROPERTY_*"):
                        if property_dir.is_dir():
                            for grantor_dir in property_dir.glob("GRANTOR_*"):
                                if grantor_dir.is_dir():
                                    grantor_dirs.append(grantor_dir)
                
                if not grantor_dirs:
                    # Fallback: sync from the output directory itself
                    grantor_dirs = [output_path]
                
                print(f"Found {len(grantor_dirs)} result directories to sync")
                
                for i, grantor_dir in enumerate(grantor_dirs, 1):
                    print(f"\n[{i}/{len(grantor_dirs)}] Syncing: {grantor_dir.name}")
                    try:
                        db.sync_from_stage3_results(grantor_dir)
                        print(f"  ✅ Synced successfully")
                    except Exception as sync_error:
                        print(f"  ⚠️  Sync failed: {sync_error}")
                        logger.warning(f"Failed to sync {grantor_dir}: {sync_error}")
                
                # Show database stats
                stats = db.get_stats()
                print(f"\n📊 DATABASE UPDATED:")
                print(f"  Total Owners: {stats['total_owners']}")
                print(f"  Total Properties: {stats['total_properties']}")
                print(f"  Database Location: {stats['database_location']}")
                print(f"\n💡 Query database with:")
                print(f"   python query_ownership_db.py --stats")
                print(f"   python query_ownership_db.py --owner \"OWNER NAME\"")
                print(f"   python query_ownership_db.py --property \"5N-66W-23-NW\"")
            except Exception as e:
                logger.error(f"Error syncing to database: {str(e)}")
                print(f"⚠️  Failed to sync to database: {str(e)}")
        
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