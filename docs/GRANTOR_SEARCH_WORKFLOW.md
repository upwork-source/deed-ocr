# Grantor Search and Download Workflow

This document explains how to use the grantor search and download functionality to automatically search for all records associated with grantors from a specific instrument number.

## Overview

The grantor search workflow performs the following steps:

1. **Initial Search**: Search for a specific instrument number
2. **Grantor & Date Extraction**: Extract all unique grantor names and recording dates from the results
3. **Grantor Search**: For each grantor, perform a comprehensive search using both grantor name and recording date filters to find related records
4. **Data Organization**: Save all results as JSON files organized by grantor
5. **PDF Download**: Download all PDF documents organized into grantor-specific folders

## Prerequisites

1. **Session ID**: You must have a valid WELD_JSESSIONID
2. **Environment Setup**: Set the session ID as an environment variable
3. **Dependencies**: Install required packages

```bash
# Set your session ID
export WELD_JSESSIONID="your_session_id_here"

# Install dependencies
pip install requests beautifulsoup4
```

## Quick Start

### Test First (Recommended)

Before running the full workflow, test your setup with a specific instrument number:

```bash
# Test with the default instrument number (1650511)
python examples/test_grantor_search.py

# Or test with a specific instrument number
python examples/test_grantor_search.py 1650511
```

This will show you:
- Whether your session ID is working
- What grantors are found for the instrument
- Basic information about the records

### Run Full Grantor Search and Download

```bash
# Basic usage - searches instrument 1650511 and downloads all grantor records
python examples/grantor_search_and_download.py 1650511

# Specify output directory
python examples/grantor_search_and_download.py 1650511 --output-dir ./my_results

# Limit number of grantors for testing
python examples/grantor_search_and_download.py 1650511 --max-grantors 2
```

## Command Line Options

```
usage: grantor_search_and_download.py [-h] [--output-dir OUTPUT_DIR] [--max-grantors MAX_GRANTORS] instrument_number

positional arguments:
  instrument_number     Instrument number to search for

optional arguments:
  -h, --help            show this help message and exit
  --output-dir OUTPUT_DIR, -o OUTPUT_DIR
                        Output directory for results (default: ./grantor_results)
  --max-grantors MAX_GRANTORS, -m MAX_GRANTORS
                        Maximum number of grantors to process (for testing)
```

## Output Structure

The script creates an organized directory structure:

```
grantor_results/
├── summary_report.json                    # Overall summary
├── GRANTOR_NAME_1/
│   ├── GRANTOR_NAME_1_results.json       # All records for this grantor
│   └── pdfs/                              # Downloaded PDFs
│       ├── 1234567.pdf
│       ├── 1234568.pdf
│       └── ...
├── GRANTOR_NAME_2/
│   ├── GRANTOR_NAME_2_results.json
│   └── pdfs/
│       └── ...
└── ...
```

### File Contents

#### Grantor Results JSON
Each grantor's JSON file contains:
```json
{
  "grantor_name": "Original Grantor Name",
  "search_date": "2024",
  "original_instrument_number": "1650511",
  "recording_dates_filter": ["01/15/2024"],
  "total_records": 15,
  "records": [
    {
      "instrument_number": "1234567",
      "document_type": "DEED",
      "recording_date": "01/15/2024",
      "grantors": ["GRANTOR NAME"],
      "grantees": ["GRANTEE NAME"],
      "legal_description": "Legal description...",
      "notes": "Any notes...",
      "download_link": "https://..."
    }
  ]
}
```

#### Summary Report
The summary report provides an overview:
```json
{
  "instrument_number": "1650511",
  "recording_dates": ["01/15/2024"],
  "total_grantors": 3,
  "grantors_processed": [
    {
      "name": "JOHN DOE",
      "records_found": 15,
      "pdfs_downloaded": 12,
      "folder": "JOHN_DOE"
    }
  ]
}
```

## Example Usage

### Basic Example
```bash
# Search for instrument 1650511 and download all grantor records
python examples/grantor_search_and_download.py 1650511
```

This will:
1. Find all grantors for instrument 1650511
2. Extract the recording date(s) from the original transaction
3. Search for all records for each grantor, using the recording date as a starting point to find related transactions
4. Download all PDFs organized by grantor folders
5. Create JSON files with all the data, including search context

**📅 Recording Date Benefits**: By including the recording date from the original instrument, the search finds more relevant records around the same time period, which often reveals related transactions, transfers, or other business dealings involving the same parties.

### Advanced Example
```bash
# Custom output directory and limited grantors for testing
python examples/grantor_search_and_download.py 1650511 \
    --output-dir ./weld_county_results \
    --max-grantors 3
```

## Programmatic Usage

You can also use the functionality programmatically:

```python
from deed_ocr.utils.weld_search import WeldCountySearcher, search_weld_records

# Search for instrument number
results = search_weld_records({"field_DocumentNumberID": "1650511"})

# Extract grantors and recording dates
grantors = set()
recording_dates = set()
for result in results:
    for grantor in result.get('grantors', []):
        if grantor and grantor.strip():
            grantors.add(grantor.strip())
    
    recording_date = result.get('recording_date')
    if recording_date and recording_date.strip():
        recording_dates.add(recording_date.strip())

recording_dates_list = list(recording_dates)

# Search each grantor with recording date context
searcher = WeldCountySearcher()
for grantor in grantors:
    search_params = {
        "field_GrantorID-holderInput": grantor,
        "field_GrantorID-holderValue": grantor
    }
    
    # Add recording date filter for more relevant results
    if recording_dates_list:
        search_params["field_RecordingDateID_DOT_StartDate"] = recording_dates_list[0]
    
    grantor_results = searcher.search(search_params)
    
    # Download PDFs
    downloaded_files = searcher.download_all_pdfs(
        grantor_results,
        output_dir=f"./results/{grantor}",
        use_instrument_numbers=True
    )
```

## Error Handling

The script includes comprehensive error handling:

- **Network Issues**: Continues with other grantors if one fails
- **Missing PDFs**: Skips documents without download links
- **Invalid Names**: Cleans grantor names for folder creation
- **Interruption**: Graceful handling of Ctrl+C

## Performance Considerations

- **Rate Limiting**: 1-second delay between PDF downloads
- **Memory Usage**: Large result sets are processed incrementally
- **Disk Space**: Ensure adequate space for PDFs (can be substantial)

## Troubleshooting

### Common Issues

1. **Session ID Expired**
   ```
   Error: PDF download request failed: 401 Client Error
   ```
   Solution: Get a new session ID from your browser

2. **Network Timeouts**
   ```
   Error: Request failed: Timeout
   ```
   Solution: Check internet connection, restart script

3. **No Results Found**
   ```
   No results found for this instrument number
   ```
   Solution: Verify instrument number is correct

### Getting a New Session ID

1. Open browser and go to Weld County Recorder site
2. Login to your account
3. Open Developer Tools (F12)
4. Go to Application/Storage tab
5. Find "JSESSIONID" cookie value
6. Set environment variable: `export WELD_JSESSIONID="new_value"`

## Tips for Large Searches

1. **Start Small**: Use `--max-grantors 2` for testing
2. **Monitor Progress**: Watch console output for real-time progress
3. **Resume Capability**: Script can be re-run safely (skips existing files)
4. **Disk Monitoring**: Check available disk space before large downloads

## Integration with Other Tools

The JSON output files can be easily integrated with other tools:

- **Excel**: Import JSON for analysis
- **Database**: Load structured data into databases
- **OCR Pipeline**: Feed PDFs into the main deed OCR workflow
- **GIS Systems**: Extract legal descriptions for mapping

This workflow provides a comprehensive solution for researching all records associated with grantors from a specific transaction. 