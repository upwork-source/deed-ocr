#!/usr/bin/env python3
"""
Script to regenerate Excel outputs from existing final_result.json files
and create combined Stage-2 outputs.
"""

import json
import logging
import os
from pathlib import Path
from typing import List, Dict, Any

# Import the necessary functions
from deed_ocr.utils.excel_converter import (
    convert_final_result_to_excel, 
    combine_excel_files_to_index,
    collect_and_rename_text_files
)

# Import TRS validation preload function
from deed_ocr.utils.trs_validator import preload_trs_dictionaries

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def regenerate_excel_for_directory(results_dir: Path) -> int:
    """
    Regenerate final_result.xlsx files for all PDF folders in the results directory.
    
    Args:
        results_dir: Path to the results directory containing PDF folders
        
    Returns:
        Number of Excel files successfully regenerated
    """
    logger.info(f"Starting Excel regeneration for directory: {results_dir}")
    
    # Find all PDF result folders (directories with final_result.json)
    pdf_folders = []
    for item in results_dir.iterdir():
        if item.is_dir() and (item / "final_result.json").exists():
            pdf_folders.append(item)
    
    logger.info(f"Found {len(pdf_folders)} PDF folders with final_result.json files")
    
    successful_count = 0
    failed_folders = []
    
    # Path to instruction.csv for column order
    instruction_csv_path = Path(__file__).resolve().parent / "instruction.csv"
    if not instruction_csv_path.exists():
        logger.warning(f"instruction.csv not found at {instruction_csv_path}, using default column order")
        instruction_csv_path = None
    
    # Get TRS validation paths from environment variables
    trs_code_complete_path = os.getenv("TRS_CODE_COMPLETE")
    trs_code_without_path = os.getenv("TRS_CODE_WITHOUT")
    counties_json_path = os.getenv("COUNTIES_JSON_PATH")
    
    # Pre-load TRS dictionaries once for better performance
    if trs_code_complete_path and trs_code_without_path:
        logger.info("Pre-loading TRS dictionaries for better performance...")
        preload_success = preload_trs_dictionaries(trs_code_complete_path, trs_code_without_path)
        if not preload_success:
            logger.warning("Failed to preload TRS dictionaries, validation may be slower")
    else:
        logger.warning("TRS dictionary paths not found in environment variables, TRS validation will be disabled")
    
    for pdf_folder in pdf_folders:
        try:
            logger.info(f"Processing {pdf_folder.name}...")
            
            # Load existing final_result.json
            final_result_json_path = pdf_folder / "final_result.json"
            with open(final_result_json_path, 'r', encoding='utf-8') as f:
                final_result = json.load(f)
            
            # Generate Excel output path
            excel_output_path = pdf_folder / "final_result.xlsx"
            
            # Convert to Excel using the updated converter
            convert_final_result_to_excel(
                final_result,
                excel_output_path,
                instruction_csv_path=instruction_csv_path,
                trs_code_complete_path=trs_code_complete_path,
                trs_code_without_path=trs_code_without_path,
                counties_json_path=counties_json_path,
                enable_trs_validation=bool(trs_code_complete_path and trs_code_without_path)
            )
            
            logger.info(f"✅ Successfully regenerated Excel for {pdf_folder.name}")
            successful_count += 1
            
        except Exception as e:
            logger.error(f"❌ Failed to regenerate Excel for {pdf_folder.name}: {str(e)}")
            failed_folders.append(pdf_folder.name)
            continue
    
    logger.info(f"Excel regeneration completed: {successful_count}/{len(pdf_folders)} successful")
    
    if failed_folders:
        logger.warning(f"Failed folders: {failed_folders}")
    
    return successful_count


def create_stage2_combined_outputs(results_dir: Path) -> None:
    """
    Create Stage-2 combined outputs including Index_Output.xlsx and doc_texts collection.
    
    Args:
        results_dir: Path to the results directory
    """
    logger.info("Creating Stage-2 combined outputs...")
    
    try:
        # 1. Create combined Index_Output.xlsx
        index_output_path = results_dir / "Index_Output.xlsx"
        instruction_csv_path = Path(__file__).resolve().parent / "instruction.csv"
        
        logger.info("Combining all Excel files into Index_Output.xlsx...")
        combine_excel_files_to_index(
            results_dir,
            index_output_path,
            instruction_csv_path=instruction_csv_path if instruction_csv_path.exists() else None
        )
        logger.info(f"✅ Combined Excel file created: {index_output_path}")
        
        # 2. Collect and rename text files
        doc_texts_dir = results_dir / "doc_texts"
        logger.info("Collecting and renaming text files...")
        collect_and_rename_text_files(results_dir, doc_texts_dir)
        logger.info(f"✅ Text files collected in: {doc_texts_dir}")
        
        logger.info("Stage-2 combined outputs completed successfully!")
        
    except Exception as e:
        logger.error(f"❌ Failed to create Stage-2 combined outputs: {str(e)}")
        raise


def main():
    """Main function to run the regeneration process."""
    # Set the results directory path
    results_dir = Path("/Users/samsulrahmadani/Documents/deed-ocr/results_new_deed_july")
    
    if not results_dir.exists():
        logger.error(f"Results directory does not exist: {results_dir}")
        return 1
    
    logger.info("=== Excel Output Regeneration Process ===")
    
    # Load environment variables from .env file if it exists
    try:
        from dotenv import load_dotenv
        load_dotenv()
        logger.info("Loaded environment variables from .env file")
    except ImportError:
        logger.warning("python-dotenv not installed, using system environment variables only")
    except Exception as e:
        logger.warning(f"Could not load .env file: {str(e)}")
    
    # Check if required environment variables are set
    required_env_vars = ["TRS_CODE_COMPLETE", "TRS_CODE_WITHOUT"]
    missing_vars = [var for var in required_env_vars if not os.getenv(var)]
    
    if missing_vars:
        logger.warning(f"Missing environment variables: {missing_vars}")
        logger.warning("TRS validation will be disabled. Set these variables in your .env file or environment.")
    else:
        logger.info("All required TRS validation environment variables are set")
    
    try:
        # Step 1: Regenerate Excel files for all PDF folders
        successful_count = regenerate_excel_for_directory(results_dir)
        
        if successful_count == 0:
            logger.error("No Excel files were regenerated successfully. Aborting combined outputs.")
            return 1
        
        # Step 2: Create Stage-2 combined outputs
        create_stage2_combined_outputs(results_dir)
        
        logger.info("=== Process completed successfully! ===")
        logger.info(f"✅ Regenerated {successful_count} Excel files")
        logger.info(f"✅ Created combined Index_Output.xlsx")
        logger.info(f"✅ Collected text files in doc_texts/")
        
        return 0
        
    except Exception as e:
        logger.error(f"❌ Process failed with error: {str(e)}")
        return 1


if __name__ == "__main__":
    exit(main()) 