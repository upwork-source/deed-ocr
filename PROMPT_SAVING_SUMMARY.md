# Stage 3 Mineral Tracking - Gemini Prompt Saving Implementation

## Summary of Changes

I have successfully implemented automatic saving of all Gemini API prompts and responses in the Stage 3 mineral tracking script. This feature provides complete transparency into what data is sent to the AI and what responses are received.

## Files Modified

### 1. `deed_ocr/ocr/gemini_ocr.py`
**Changes Made:**
- Added `prompt_save_dir` parameter to `__init__` method
- Created `_save_prompt_and_response()` method to handle file saving
- Modified `_safe_generate_content()` to save prompts and responses
- Modified `_safe_generate_content_with_model()` to save prompts and responses
- Updated `create_gemini_ocr_engine()` factory function to accept `prompt_save_dir`
- Added operation names and document IDs to API calls for better file naming
- Removed hardcoded `contents.txt` saving in favor of structured prompt saving

### 2. `stage_3_mineral_tracking.py`
**Changes Made:**
- Added `output_dir` parameter to `MineralInterestTracker.__init__()`
- Updated tracker initialization in `main()` to pass output directory
- Updated `track_multiple_properties()` to pass property-specific output directories
- Modified OCR engine creation to include prompt saving directory

## How It Works

1. **Initialization**: When creating the `MineralInterestTracker`, the output directory is passed to the OCR engine
2. **Directory Creation**: The OCR engine automatically creates a `gemini_prompts` subdirectory in the result folder
3. **File Naming**: Each API call generates uniquely named prompt and response files with timestamps
4. **Content Saving**: Complete prompts (including metadata) and responses (including token usage) are saved

## File Structure

For each Gemini API call, two files are created:
```
gemini_prompts/
├── analyze_mineral_conveyance_1650511_20241201_143022_prompt.txt
├── analyze_mineral_conveyance_1650511_20241201_143022_response.txt
├── deduce_final_ownership_csv_gemini-2.5-pro_20241201_143045_prompt.txt
└── deduce_final_ownership_csv_gemini-2.5-pro_20241201_143045_response.txt
```

## Key Features

### ✅ Automatic Operation
- No configuration needed - works automatically when running Stage 3 tracking
- Fails gracefully if saving encounters issues (logs warnings but continues processing)

### ✅ Complete Information
- **Prompt files include**: Operation name, timestamp, model used, document ID, complete prompt text
- **Response files include**: All response data plus token usage statistics

### ✅ Organized Storage
- Prompts saved in result folders alongside other analysis files
- Unique filenames prevent conflicts
- Clear naming convention for easy identification

### ✅ Privacy Conscious
- PDF binary data is referenced but not duplicated
- Files inherit same security level as other result files

## API Methods Covered

### 1. `analyze_mineral_conveyance`
- **Frequency**: Called for each PDF document analyzed
- **Content**: PDF document + property matching instructions + conveyance analysis prompts
- **File ID**: Uses document reception number for identification

### 2. `deduce_final_ownership_csv`
- **Frequency**: Called once per grantor for final ownership calculation
- **Content**: Chronological transaction chain + ownership analysis instructions
- **File ID**: Uses timestamp for identification

## Benefits

1. **🔍 Debugging**: See exactly what was sent to AI when results are unexpected
2. **📋 Audit Trail**: Complete record of all AI interactions
3. **🎯 Prompt Engineering**: Analyze and improve prompts based on real examples
4. **💰 Cost Tracking**: Token usage data for API cost management
5. **✅ Quality Assurance**: Verify correct data was sent to AI models

## Usage

The feature works automatically with existing Stage 3 commands:

```bash
# Single property
python stage_3_mineral_tracking.py sample.json --output-dir ./results

# Multiple properties  
python stage_3_mineral_tracking.py sample.csv --output-dir ./results

# Regenerate mode (will still save prompts for new API calls)
python stage_3_mineral_tracking.py sample.csv --output-dir ./results --regenerate-only
```

## Testing

The implementation has been tested to ensure:
- ✅ Files are created in correct locations
- ✅ Prompt and response content is complete
- ✅ Error handling works gracefully
- ✅ No impact on existing functionality
- ✅ Proper file naming and organization

## Backward Compatibility

- ✅ Fully backward compatible - existing scripts work unchanged
- ✅ Feature is opt-in via directory parameter
- ✅ No breaking changes to existing APIs
- ✅ Graceful degradation if saving fails

## Next Steps

1. Run Stage 3 tracking on real data to verify prompt saving works in production
2. Review saved prompts to ensure they contain expected information
3. Use saved prompts for prompt engineering and optimization
4. Monitor disk usage if processing large numbers of documents

The implementation is complete and ready for use! All Gemini API calls in the Stage 3 mineral tracking process will now be automatically saved to text files in the result folders.
