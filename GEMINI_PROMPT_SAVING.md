# Gemini Prompt Saving Feature

## Overview

The Stage 3 Mineral Tracking script now automatically saves all prompts sent to the Gemini API and their corresponding responses to text files in the result folder. This feature helps with debugging, analysis review, and understanding exactly what data was sent to the AI model.

## What Gets Saved

### For Each API Call:
1. **Prompt File** (`*_prompt.txt`): Contains the complete prompt sent to Gemini
2. **Response File** (`*_response.txt`): Contains the complete response from Gemini

### Information Included in Prompt Files:
- Operation name (e.g., `analyze_mineral_conveyance`, `deduce_final_ownership_csv`)
- Timestamp of the API call
- Model used (e.g., `gemini-2.5-flash`, `gemini-2.5-pro`)
- Document ID (when applicable)
- Complete prompt text
- Binary data indicators (for PDF attachments)

### Information Included in Response Files:
- Operation name and metadata
- Complete response text from Gemini
- Token usage statistics (input tokens, output tokens, total tokens)

## File Organization

The prompts are saved in a `gemini_prompts` directory within each result folder:

```
results/
├── PROPERTY_1_1650511/
│   ├── GRANTOR_1_WILLIAM_HEISER/
│   │   ├── generation_1/
│   │   │   └── WILLIAM_HEISER/
│   │   │       ├── pdfs/
│   │   │       ├── llm_analysis/
│   │   │       └── gemini_prompts/          # ← Prompts saved here
│   │   │           ├── analyze_mineral_conveyance_1234567_20241201_143022_prompt.txt
│   │   │           ├── analyze_mineral_conveyance_1234567_20241201_143022_response.txt
│   │   │           ├── deduce_final_ownership_csv_20241201_143045_prompt.txt
│   │   │           └── deduce_final_ownership_csv_20241201_143045_response.txt
│   │   └── final_ownership_analysis.json
│   └── combined_final_results.json
└── gemini_prompts/                          # ← Top-level prompts for multi-property operations
```

## File Naming Convention

Prompt and response files follow this naming pattern:
```
{operation_name}_{document_id}_{timestamp}_{type}.txt
```

Where:
- `operation_name`: The API method being called (e.g., `analyze_mineral_conveyance`)
- `document_id`: Document identifier when applicable (e.g., reception number)
- `timestamp`: Format `YYYYMMDD_HHMMSS`
- `type`: Either `prompt` or `response`

Examples:
- `analyze_mineral_conveyance_1650511_20241201_143022_prompt.txt`
- `deduce_final_ownership_csv_gemini-2.5-pro_20241201_143045_response.txt`

## Operations That Save Prompts

### 1. analyze_mineral_conveyance
- **When**: For each PDF document analyzed
- **Content**: PDF document + property matching instructions
- **File ID**: Uses document/reception number from PDF filename

### 2. deduce_final_ownership_csv
- **When**: When generating final ownership analysis
- **Content**: All chronological transaction data + analysis instructions
- **File ID**: Uses timestamp only (no specific document)

## Benefits

1. **Debugging**: Review exact prompts sent to AI when results are unexpected
2. **Audit Trail**: Complete record of all AI interactions for compliance
3. **Prompt Engineering**: Analyze and improve prompts based on saved examples
4. **Cost Analysis**: Token usage tracking for API cost management
5. **Quality Assurance**: Verify that correct data was sent to the AI model

## Configuration

The prompt saving feature is automatically enabled when running Stage 3 Mineral Tracking. No additional configuration is required.

### Programmatic Usage

If using the OCR engine directly in code:

```python
from deed_ocr.ocr.gemini_ocr import create_gemini_ocr_engine

# Create engine with prompt saving
ocr_engine = create_gemini_ocr_engine(
    api_key="your-api-key",
    model="gemini-2.5-flash",
    prompt_save_dir="/path/to/results"  # Enable prompt saving
)

# Or without prompt saving
ocr_engine = create_gemini_ocr_engine(
    api_key="your-api-key",
    model="gemini-2.5-flash"
    # prompt_save_dir=None (default)
)
```

## File Size Considerations

- Prompt files can be large (10-100 KB) due to detailed instructions
- Response files are typically smaller (1-10 KB) containing JSON responses
- PDF documents are not duplicated - only referenced as "[Binary data - X bytes]"
- Consider disk space when processing many documents

## Privacy and Security

- Prompt files contain all property information sent to the AI
- Response files contain AI analysis results
- These files should be treated with the same security level as other result files
- Consider data retention policies for these debugging files

## Troubleshooting

### No Prompt Files Created
- Check that the output directory has write permissions
- Verify that the `prompt_save_dir` parameter is being passed correctly
- Look for warning messages in the log about failed prompt saving

### Incomplete Files
- Check disk space availability
- Verify file system supports the filename length and characters used
- Review error logs for file I/O issues

## Implementation Details

The prompt saving functionality is implemented in the `GeminiOCREngine` class:

- `_save_prompt_and_response()`: Core method that saves files
- `_safe_generate_content()`: Calls save method after successful API calls
- `_safe_generate_content_with_model()`: Calls save method for model-specific calls

The feature is designed to be robust and will continue operation even if saving fails, logging warnings instead of stopping execution.
