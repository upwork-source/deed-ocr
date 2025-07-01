#!/usr/bin/env python3
"""
Test script to regenerate Excel and TRS validation for a specific folder.
Tests the new circular reference protection and TRS caching system.
"""

import json
import logging
import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

# Import the necessary functions
from deed_ocr.utils.excel_converter import convert_final_result_to_excel
from deed_ocr.utils.trs_validator import (
    TRSValidator, 
    create_trs_validation_excel, 
    preload_trs_dictionaries,
    get_trs_cache_info,
    clear_trs_cache
)

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def test_specific_folder(folder_path: Path) -> bool:
    """
    Test TRS validation and Excel regeneration for a specific folder.
    
    Args:
        folder_path: Path to the PDF result folder
        
    Returns:
        True if successful, False otherwise
    """
    logger.info(f"=== Testing folder: {folder_path} ===")
    
    if not folder_path.exists():
        logger.error(f"Folder does not exist: {folder_path}")
        return False
    
    # Check for final_result.json
    final_result_json_path = folder_path / "final_result.json"
    if not final_result_json_path.exists():
        logger.error(f"final_result.json not found in {folder_path}")
        return False
    
    try:
        # Step 1: Load final_result.json
        logger.info("Step 1: Loading final_result.json...")
        with open(final_result_json_path, 'r', encoding='utf-8') as f:
            final_result = json.load(f)
        logger.info(f"✅ Loaded final_result.json successfully")
        
        # Step 2: Check TRS cache before loading
        logger.info("Step 2: Checking TRS cache status...")
        cache_info_before = get_trs_cache_info()
        logger.info(f"Cache status before: {cache_info_before}")
        
        # Step 3: Pre-load TRS dictionaries (test caching)
        logger.info("Step 3: Pre-loading TRS dictionaries...")
        trs_code_complete_path = os.getenv("TRS_CODE_COMPLETE")
        trs_code_without_path = os.getenv("TRS_CODE_WITHOUT")
        counties_json_path = os.getenv("COUNTIES_JSON_PATH")
        
        if not trs_code_complete_path:
            logger.warning("TRS_CODE_COMPLETE environment variable not set")
        if not trs_code_without_path:
            logger.warning("TRS_CODE_WITHOUT environment variable not set")
        if not counties_json_path:
            logger.warning("COUNTIES_JSON_PATH environment variable not set")
        
        preload_success = preload_trs_dictionaries(trs_code_complete_path, trs_code_without_path)
        logger.info(f"TRS dictionaries pre-load success: {preload_success}")
        
        # Check cache after loading
        cache_info_after = get_trs_cache_info()
        logger.info(f"Cache status after: {cache_info_after}")
        
        # Step 4: Regenerate final_result.xlsx with TRS validation
        logger.info("Step 4: Regenerating final_result.xlsx...")
        excel_output_path = folder_path / "final_result.xlsx"
        
        # Backup existing file if it exists
        if excel_output_path.exists():
            backup_path = folder_path / "final_result_backup.xlsx"
            import shutil
            shutil.copy2(excel_output_path, backup_path)
            logger.info(f"Backed up existing Excel file to {backup_path}")
        
        convert_final_result_to_excel(
            final_result,
            excel_output_path,
            instruction_csv_path=Path("instruction.csv") if Path("instruction.csv").exists() else None,
            trs_code_complete_path=trs_code_complete_path,
            trs_code_without_path=trs_code_without_path,
            counties_json_path=counties_json_path,
            enable_trs_validation=True
        )
        logger.info(f"✅ Successfully regenerated final_result.xlsx")
        
        # Step 5: Create TRS validation Excel
        logger.info("Step 5: Creating TRS validation Excel...")
        
        # Extract TRS details from final_result
        trs_details_list = final_result.get("TRS_details", [])
        if not isinstance(trs_details_list, list):
            trs_details_list = [trs_details_list] if trs_details_list else []
        
        if trs_details_list:
            # Extract document state
            document_state = None
            if "details" in final_result and isinstance(final_result["details"], dict):
                document_state = final_result["details"].get("state")
            
            # Initialize TRS validator (will use cached dictionaries)
            logger.info("Initializing TRS validator (should use cached dictionaries)...")
            validator = TRSValidator(trs_code_complete_path, trs_code_without_path, counties_json_path)
            
            # Validate TRS details
            logger.info(f"Validating {len(trs_details_list)} TRS entries...")
            validation_results = validator.validate_trs_list(trs_details_list, document_state)
            
            # Create TRS validation Excel
            trs_validation_excel_path = folder_path / "trs_validation.xlsx"
            
            # Backup existing file if it exists
            if trs_validation_excel_path.exists():
                backup_path = folder_path / "trs_validation_backup.xlsx"
                import shutil
                shutil.copy2(trs_validation_excel_path, backup_path)
                logger.info(f"Backed up existing TRS validation file to {backup_path}")
            
            create_trs_validation_excel(
                trs_details_list,
                validation_results,
                trs_validation_excel_path,
                folder_path.name
            )
            
            # Log validation summary
            valid_count = sum(1 for result in validation_results if result.is_valid)
            total_count = len(validation_results)
            logger.info(f"✅ TRS validation completed: {valid_count}/{total_count} valid entries")
            logger.info(f"✅ TRS validation Excel saved to {trs_validation_excel_path}")
            
            # Log details about valid/invalid entries
            for i, (trs_detail, result) in enumerate(zip(trs_details_list, validation_results)):
                status = "✅ VALID" if result.is_valid else "❌ INVALID"
                township = trs_detail.get("Township", "")
                range_val = trs_detail.get("Range", "")
                section = trs_detail.get("Section", "")
                county = trs_detail.get("County", "")
                logger.info(f"  TRS {i+1}: {status} - T{township} R{range_val} S{section} {county}")
                if not result.is_valid:
                    logger.info(f"    Error: {result.error_message}")
        else:
            logger.info("No TRS details found in final_result.json")
        
        # Step 6: Test cache persistence (create another validator)
        logger.info("Step 6: Testing cache persistence...")
        validator2 = TRSValidator(trs_code_complete_path, trs_code_without_path, counties_json_path)
        cache_info_final = get_trs_cache_info()
        logger.info(f"Cache status after second validator: {cache_info_final}")
        
        logger.info("🎉 All tests completed successfully!")
        return True
        
    except Exception as e:
        logger.error(f"❌ Error during testing: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Main function to run the test."""
    
    # Test folder path
    test_folder = Path("/Users/samsulrahmadani/Documents/deed-ocr/results_mineral_deed_etc/63095-1")
    
    logger.info("=== TRS Validation and Excel Regeneration Test ===")
    logger.info(f"Test folder: {test_folder}")
    
    # Check environment variables
    logger.info("Checking environment variables...")
    env_vars = {
        "TRS_CODE_COMPLETE": os.getenv("TRS_CODE_COMPLETE"),
        "TRS_CODE_WITHOUT": os.getenv("TRS_CODE_WITHOUT"),
        "COUNTIES_JSON_PATH": os.getenv("COUNTIES_JSON_PATH")
    }
    
    for var_name, var_value in env_vars.items():
        if var_value:
            if Path(var_value).exists():
                logger.info(f"✅ {var_name}: {var_value}")
            else:
                logger.warning(f"⚠️  {var_name}: {var_value} (file not found)")
        else:
            logger.warning(f"⚠️  {var_name}: not set")
    
    # Clear cache to test fresh loading
    logger.info("Clearing TRS cache to test fresh loading...")
    clear_trs_cache()
    
    # Run the test
    success = test_specific_folder(test_folder)
    
    if success:
        logger.info("🎉 Test completed successfully!")
        return 0
    else:
        logger.error("❌ Test failed!")
        return 1


if __name__ == "__main__":
    exit(main()) 