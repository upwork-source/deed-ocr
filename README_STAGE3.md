# Stage 3: Mineral Interest Ownership Tracking

This script tracks mineral interest ownership through time by analyzing Weld County records and using Gemini AI to identify conveyances of specific mineral interests.

## Overview

The Stage 3 script performs the following workflow:

1. **Input**: Takes initial ownership data (CSV or JSON format) with reception number and property details
2. **Reception Lookup**: Searches Weld County records by reception number to get actual grantor names
3. **Grantor Search**: Searches for all documents where those grantors are listed, starting from document date
4. **Download**: Downloads all relevant PDFs chronologically (sorted by recording date)
5. **Analyze**: Uses Gemini AI to analyze each PDF to determine if it conveys mineral interest for the specific property
6. **Track**: Updates ownership chain based on conveyances found
7. **Repeat**: Continues with new owners until no more conveyances are found

## Prerequisites

### Environment Variables
```bash
export WELD_JSESSIONID="your_weld_county_session_id"
export GOOGLE_AI_API_KEY="your_google_ai_api_key"
```

### Python Packages
```bash
pip install requests beautifulsoup4 google-generativeai pathlib
```

## Input Format

Stage 3 now supports both CSV and JSON input formats for maximum flexibility.

### CSV Format (Recommended for Multiple Properties)

CSV files should have column headers matching the expected field names. Each row represents one property to track.

```csv
reception_number,Township,Range,Section,aliquot,County,Document_Date,Gross_Acreage,Owners_MI%,Estimated_NM
1650511,7N,60W,32,W2,Weld,1974-09-26,640,100,640
1757433,8N,61W,15,SE,Weld,1975-03-15,160,100,160
1800679,9N,62W,22,NW1/4,Weld,1976-08-10,160,100,160
```

**Supported CSV Column Names** (flexible matching):
- **reception_number**: `reception_number`, `Reception_Number`, `Rec_No`, `Rec. No.`
- **Township**: `Township`, `township`, `T`
- **Range**: `Range`, `range`, `R`
- **Section**: `Section`, `section`, `S`
- **aliquot**: `aliquot`, `Aliquot`, `Aliquot_Part`, `Aliquot Part`
- **County**: `County`, `county`
- **Document_Date**: `Document_Date`, `document_date`, `Date`, `Recording_Date`
- **Gross_Acreage**: `Gross_Acreage`, `gross_acreage`, `Gross Acreage`, `Acreage`
- **Owners_MI**: `Owners_MI%`, `Owners_MI`, `owners_mi`, `MI%`, `MI_Percent`
- **Estimated_NM**: `Estimated_NM`, `estimated_nm`, `Estimated NM`, `Net_Mineral_Acres`

### JSON Format (Backward Compatibility)

Single property object:
```json
{
    "reception_number": "1650511",
    "Township": "7N",
    "Range": "60W", 
    "Section": "32",
    "aliquot": "W2",
    "County": "Weld",
    "Document_Date": "1974-09-26",
    "Gross_Acreage": 640,
    "Owners_MI": 100,
    "Estimated_NM": 640
}
```

Multiple properties array:
```json
[
    {
        "reception_number": "1650511",
        "Township": "7N",
        "Range": "60W",
        "Section": "32",
        "aliquot": "W2",
        "County": "Weld",
        "Document_Date": "1974-09-26",
        "Gross_Acreage": 640,
        "Owners_MI": 100,
        "Estimated_NM": 640
    },
    {
        "reception_number": "1757433",
        "Township": "8N",
        "Range": "61W",
        "Section": "15",
        "aliquot": "SE",
        "County": "Weld",
        "Document_Date": "1975-03-15",
        "Gross_Acreage": 160,
        "Owners_MI": 100,
        "Estimated_NM": 160
    }
]
```

### Field Descriptions

- **reception_number**: Original reception/recording number from county records (REQUIRED - used to lookup grantor names)
- **Township**: Township designation (e.g., "7N")
- **Range**: Range designation (e.g., "60W")
- **Section**: Section number (e.g., "32")
- **aliquot**: Aliquot description (e.g., "W2", "SE", "NW1/4")
- **County**: County name (e.g., "Weld")
- **Document_Date**: Original document date in YYYY-MM-DD format
- **Gross_Acreage**: Total acreage of the property
- **Owners_MI**: Initial mineral interest percentage (usually 100)
- **Estimated_NM**: Estimated net mineral acres

**Note**: Grantor names are automatically retrieved from the county records using the reception number, ensuring we get the exact names as they appear in the official records.

### CSV Advantages

- **📊 Excel Integration**: Easy to create and edit in Excel or Google Sheets
- **🔄 Batch Processing**: Process multiple properties in a single run
- **✅ Flexible Headers**: Supports various column name formats for compatibility
- **🎯 Data Validation**: Automatic type conversion and default value handling
- **📝 Easy Review**: Human-readable format for data verification

## Usage

### CSV Input (Recommended for Multiple Properties)
```bash
# Basic usage with CSV file
python stage_3_mineral_tracking.py stage3_sample.csv

# With custom output directory
python stage_3_mineral_tracking.py stage3_sample.csv --output-dir ./my_results

# With all options
python stage_3_mineral_tracking.py stage3_sample.csv \
    --output-dir ./my_results \
    --api-key YOUR_API_KEY \
    --jsessionid YOUR_SESSION_ID
```

### JSON Input (Backward Compatibility)
```bash
# Basic usage with JSON file
python stage_3_mineral_tracking.py script_3_sample.json

# With options
python stage_3_mineral_tracking.py script_3_sample.json \
    --output-dir ./my_results \
    --api-key YOUR_API_KEY \
    --jsessionid YOUR_SESSION_ID
```

### Test with Sample Data
```bash
# Test CSV functionality
python test_csv_input.py

# Test original JSON functionality  
python test_stage3_sample.py
```

## Output Structure

The script creates a comprehensive directory structure with chain-of-title tracking:

```
output_directory/
├── chain_of_title.csv                      # NEW: Chain of title in CSV format
├── chain_of_title.xlsx                     # NEW: Chain of title in Excel format (multiple sheets)
├── initial_reception_search.json           # Results from reception number lookup
├── final_mineral_tracking_results.json     # Complete results summary
├── ownership_state_generation_1.json       # Generation 1 state
├── ownership_state_generation_2.json       # Generation 2 state
├── ...
├── generation_1/                           # First generation processing
│   ├── William_Heiser/                     # Individual grantor folder
│   │   ├── pdfs/                           # Downloaded PDFs (skips if exists)
│   │   │   ├── 1757433.pdf
│   │   │   ├── 1800679.pdf
│   │   │   └── ...
│   │   ├── llm_analysis/                   # NEW: LLM analysis results
│   │   │   ├── 1757433_analysis.json
│   │   │   ├── 1800679_analysis.json
│   │   │   └── ...
│   │   └── William_Heiser_search_results.json
│   └── ...
├── generation_2/                           # Second generation processing
│   └── ...
└── ...
```

## Key Output Files

### chain_of_title.csv / chain_of_title.xlsx
**NEW MAIN OUTPUT**: Chain of title tracking similar to the provided example CSV format:
- **Grantor**: Person/entity conveying the interest
- **Rec. No.**: Reception/instrument number
- **Grantee**: Person/entity receiving the interest
- **Type of Instrument**: Document type (OGL, Deed, Heirship Determination, etc.)
- **Township/Range/Section/Aliquot**: Property description
- **MI Grantee**: Mineral interest percentage received by grantee
- **MI Grantor**: Mineral interest percentage held by grantor
- **Examiner Notes**: Analysis and details about the conveyance
- **Instrument Date**: Date of the legal document
- **Recording Date**: Date recorded in county records

**Excel file includes multiple sheets:**
- **Chain of Title**: Complete chronological chain
- **Summary**: Statistics by generation
- **Current Ownership**: Final ownership status

### final_mineral_tracking_results.json
Contains the complete tracking results including:
- Final ownership list with current owners
- Processing summary for each generation
- Complete conveyance chain
- Export file paths
- Metadata about the tracking process

### LLM Analysis Files
Each `XXXX_analysis.json` contains:
- Complete AI analysis of the document
- Property matching results
- Mineral interest detection
- Grantor/grantee extraction
- Confidence levels and notes
- **Saved for manual review and verification**

### Generation State Files
Each `ownership_state_generation_X.json` contains:
- Owners processed in that generation
- Conveyances found
- Current ownership at end of generation
- Detailed analysis results

## How the Tracking Works

### 1. Property Matching
The AI analyzes each PDF to determine if it describes the same or overlapping property by matching:
- Township, Range, Section
- Aliquot overlap (e.g., "W2" overlaps with "W1/2", "NW", etc.)

### 2. Mineral Interest Detection
The AI looks for specific language indicating mineral interest conveyance:
- "mineral rights"
- "oil and gas rights" 
- "oil, gas and mineral interests"
- "undivided mineral interest"

### 3. Ownership Calculation
The system handles various fraction formats:
- Simple fractions: "1/2", "1/4", "3/8"
- Percentages: "50%", "25%"
- Written fractions: "undivided one-half interest"
- Reservations: "except and reserve 1/4 mineral interest"

### 4. Chain Tracking
For each conveyance, the system:
- Updates the grantor's remaining interest (if any reserved)
- Creates new ownership records for grantees
- Calculates new mineral interest percentages
- Updates estimated net mineral acres

## Example Workflow

Starting with reception number 1650511:

1. **Reception Lookup**: Search reception 1650511 → finds "William Heiser" as grantor
2. **Generation 1**: Search for all documents where William Heiser is grantor (starting 09/26/1974)
3. **Analysis**: AI finds that document 1800679 conveys "undivided 1/2 mineral interest" to John Smith for T7N R60W S32 W2
4. **Update**: 
   - William Heiser: 50% remaining
   - John Smith: 50% new owner
5. **Generation 2**: Search for documents where John Smith is grantor
6. **Continue**: Until no more conveyances found

## Troubleshooting

### Common Issues

1. **Session ID expired**: Get a new WELD_JSESSIONID by logging into Weld County website
2. **API rate limits**: The script includes automatic retry with exponential backoff
3. **PDF download failures**: Script continues with other documents and logs errors
4. **AI analysis errors**: Fallback handling ensures the process continues

### Debug Information

The script provides detailed logging including:
- Search results for each grantor
- PDF download status
- AI analysis confidence levels
- Ownership calculations
- Generation processing status

## New Features & Improvements

### ✅ **Chain of Title Export**
- CSV and Excel formats matching industry standards
- Chronological tracking of ownership changes
- Multiple Excel sheets for different views

### ✅ **Efficiency Improvements**
- **Skip Existing Downloads**: Won't re-download PDFs that already exist
- **Cached LLM Analysis**: Saves and reuses AI analysis results
- **Parallel Processing**: Processes multiple documents efficiently

### ✅ **Enhanced Output**
- **Detailed LLM Analysis**: Every AI analysis saved for manual review
- **Better Logging**: Clear step-by-step progress tracking
- **Multiple Formats**: JSON, CSV, and Excel exports

## Limitations

1. **County Scope**: Currently only works with Weld County records
2. **Property Matching**: Relies on AI interpretation of legal descriptions
3. **Fraction Parsing**: May need manual review for complex ownership structures
4. **Historical Records**: Limited by availability in county database

## Next Steps

After running the tracking:

1. **Review Results**: Check the final ownership list for accuracy
2. **Verify Conveyances**: Review the AI analysis for each relevant document
3. **Manual Validation**: Cross-check complex ownership calculations
4. **Export Data**: Use the JSON results for further analysis or reporting

## Support

For issues or questions:
1. Check the error logs in the output directory
2. Review the AI analysis confidence levels
3. Validate the input data format
4. Ensure environment variables are set correctly 