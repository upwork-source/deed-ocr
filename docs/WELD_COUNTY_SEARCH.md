# Weld County Recorder Search

This module provides functionality to search the Weld County Recorder's office database and retrieve structured data from search results.

## Features

- ✅ Modular search functionality with configurable parameters
- ✅ JSON output with structured data extraction
- ✅ Support for all major search fields (document number, dates, names, legal descriptions)
- ✅ Command-line interface integration
- ✅ Environment variable configuration for session management
- ✅ Error handling and validation
- ✅ Pagination support

## Setup

### 1. Environment Configuration

Add your Weld County session ID to your `.env` file:

```bash
# Weld County Recorder Search
WELD_JSESSIONID=your_session_id_here
```

### 2. Obtaining Session ID

1. Go to [Weld County Recorder's Office](https://weldrecorder.weldgov.com)
2. Log in to your account (if required)
3. Open your browser's Developer Tools (F12)
4. Go to the Network tab
5. Perform any search on the website
6. Look for requests to `weldrecorder.weldgov.com`
7. In the request headers, find the `Cookie` header
8. Copy the `JSESSIONID` value (e.g., `JSESSIONID=3E9CAF22A1AD6AF832FA0E28176A0AA5`)

### 3. Install Dependencies

The required dependencies should already be installed if you've set up the main deed-ocr package:

```bash
pip install requests beautifulsoup4
```

## Usage

### Command Line Interface

The Weld County search functionality is integrated into the main deed-ocr CLI:

```bash
# Search by document number
deed-ocr weld-search --document-number 4977647

# Search by grantor name and date range
deed-ocr weld-search --grantor "WICKSTROM DONALD L" --start-date "12/12/2002"

# Search by legal description (Section, Township, Range)
deed-ocr weld-search --section 26 --township 7 --range 60

# Search with multiple criteria and save to file
deed-ocr weld-search \
    --grantor "SMITH" \
    --document-type "OIL & GAS LEASE" \
    --start-date "01/01/2023" \
    --output results.json \
    --verbose

# Search by date range only
deed-ocr weld-search \
    --start-date "01/01/2024" \
    --end-date "01/31/2024" \
    --verbose
```

#### Available CLI Options

| Option | Short | Description |
|--------|-------|-------------|
| `--document-number` | `-d` | Document number to search for |
| `--start-date` | `-s` | Start recording date (MM/DD/YYYY format) |
| `--end-date` | `-e` | End recording date (MM/DD/YYYY format) |
| `--grantor` | `-g` | Grantor name to search for |
| `--grantee` | | Grantee name to search for |
| `--document-type` | `-t` | Document type (e.g., 'OIL & GAS LEASE', 'DEED') |
| `--section` | | Section number for PLSS search |
| `--township` | | Township for PLSS search |
| `--range` | | Range for PLSS search |
| `--output` | `-o` | Output file path for results |
| `--page` | `-p` | Page number for results (default: 1) |
| `--jsessionid` | | Session ID (overrides env var) |
| `--verbose` | `-v` | Enable verbose output |

### Python API

You can also use the search functionality directly in Python:

```python
from deed_ocr.utils.weld_search import search_weld_records, WeldCountySearchError

# Search by document number
try:
    results = search_weld_records({
        "field_DocumentNumberID": "4977647"
    })
    print(f"Found {len(results)} results")
    for result in results:
        print(f"- {result['instrument_number']}: {result['document_type']}")
except WeldCountySearchError as e:
    print(f"Search failed: {e}")

# Search by grantor and date range
results = search_weld_records({
    "field_GrantorID-holderInput": "WICKSTROM DONALD L",
    "field_GrantorID-holderValue": "WICKSTROM DONALD L",
    "field_RecordingDateID_DOT_StartDate": "12/12/2002"
})

# Search with custom session ID
results = search_weld_records(
    search_params={"field_DocumentNumberID": "12345"},
    jsessionid="your_session_id"
)
```

### Advanced Usage with WeldCountySearcher Class

```python
from deed_ocr.utils.weld_search import WeldCountySearcher

# Create searcher instance
searcher = WeldCountySearcher(jsessionid="your_session_id")

# Perform multiple searches with the same session
results1 = searcher.search({"field_DocumentNumberID": "12345"})
results2 = searcher.search({"field_GrantorID-holderInput": "SMITH"})

# Search specific page
results = searcher.search(
    search_params={"field_GrantorID-holderInput": "JOHNSON"}, 
    page=2
)
```

## Output Format

The search returns a list of dictionaries with the following structure:

```json
[
  {
    "instrument_number": "4977647",
    "document_type": "OIL & GAS LEASE",
    "recording_date": "08/20/2024",
    "grantors": ["WICKSTROM DONALD L", "WICKSTROM PATRICIA R"],
    "grantees": ["PRH HOLDINGS LLC"],
    "legal_description": "Section: 26 Township: 7 Range: 60 SEE RECORD",
    "notes": "",
    "download_link": "https://weldrecorder.weldgov.com/web/document/DOC788S4723?search=DOCSEARCH524S12"
  }
]
```

### Field Descriptions

- `instrument_number`: The document's instrument/recording number
- `document_type`: Type of document (e.g., "OIL & GAS LEASE", "DEED", "RIGHT OF WAY")
- `recording_date`: Date when the document was recorded (MM/DD/YYYY)
- `grantors`: List of grantor names
- `grantees`: List of grantee names  
- `legal_description`: Legal description text
- `notes`: Any additional notes
- `download_link`: Direct link to view/download the document

## Search Parameters

The following search parameters are supported (corresponding to the Weld County search form):

### Core Parameters
- `field_DocumentNumberID`: Document number
- `field_RecordingDateID_DOT_StartDate`: Start recording date
- `field_RecordingDateID_DOT_EndDate`: End recording date

### Name Parameters
- `field_GrantorID-holderInput`: Grantor name (search field)
- `field_GrantorID-holderValue`: Grantor name (value field)
- `field_GranteeID`: Grantee name
- `field_BothNamesID`: Search both grantor and grantee

### Legal Description Parameters
- `field_PLSSLegalID_DOT_Section`: Section number
- `field_PLSSLegalID_DOT_Township`: Township
- `field_PLSSLegalID_DOT_Range`: Range
- `field_PLSSLegalID_DOT_Tract`: Tract
- `field_PlattedLegalID_DOT_Subdivision`: Subdivision
- `field_PlattedLegalID_DOT_Lot`: Lot number
- `field_PlattedLegalID_DOT_Block`: Block number

### Document Type Parameters
- `field_selfservice_documentTypes`: Document type filter

### Book/Page Parameters
- `field_BookPageID_DOT_Book`: Book number
- `field_BookPageID_DOT_Page`: Page number

## Examples

### Example: Search for Oil & Gas Leases

```python
results = search_weld_records({
    "field_selfservice_documentTypes": "OIL & GAS LEASE",
    "field_RecordingDateID_DOT_StartDate": "01/01/2024"
})

print(f"Found {len(results)} oil & gas leases since 2024")
for result in results:
    print(f"- {result['instrument_number']}: {', '.join(result['grantors'])} → {', '.join(result['grantees'])}")
```

### Example: Search by Legal Description

```python
results = search_weld_records({
    "field_PLSSLegalID_DOT_Section": "26",
    "field_PLSSLegalID_DOT_Township": "7", 
    "field_PLSSLegalID_DOT_Range": "60"
})

print(f"Found {len(results)} records for Section 26, T7N, R60W")
```

### Example: Complex Search with Multiple Criteria

```python
results = search_weld_records({
    "field_GrantorID-holderInput": "LLC",
    "field_GrantorID-holderValue": "LLC",
    "field_selfservice_documentTypes": "DEED",
    "field_RecordingDateID_DOT_StartDate": "01/01/2023",
    "field_RecordingDateID_DOT_EndDate": "12/31/2023"
})

print(f"Found {len(results)} deeds from LLCs in 2023")
```

## Error Handling

The module provides comprehensive error handling:

```python
from deed_ocr.utils.weld_search import WeldCountySearchError

try:
    results = search_weld_records(search_params)
except WeldCountySearchError as e:
    print(f"Search failed: {e}")
    # Handle specific search errors (network, authentication, etc.)
except Exception as e:
    print(f"Unexpected error: {e}")
    # Handle other unexpected errors
```

## Integration with Deed OCR Workflow

The Weld County search functionality is designed to integrate seamlessly with the existing deed-ocr workflow:

1. **Research Phase**: Use Weld County search to find relevant documents
2. **Download Phase**: Use the download links to obtain PDF files
3. **Processing Phase**: Use the main deed-ocr functionality to extract structured data from PDFs
4. **Validation Phase**: Cross-reference extracted data with search results

## Troubleshooting

### Common Issues

1. **"JSESSIONID is required" Error**
   - Ensure `WELD_JSESSIONID` is set in your environment
   - Check that the session ID is valid and not expired
   - Try obtaining a fresh session ID from your browser

2. **"Request failed" Errors**
   - Check your internet connection
   - Verify the Weld County website is accessible
   - Session may have expired - obtain a new JSESSIONID

3. **No Results Found**
   - Verify search parameters are correct
   - Try broader search criteria
   - Check date formats (must be MM/DD/YYYY)

4. **Parsing Errors**
   - The website structure may have changed
   - File an issue if this occurs consistently

### Session Management

Session IDs typically expire after a period of inactivity. If you encounter authentication errors:

1. Log into the Weld County website in your browser
2. Obtain a fresh JSESSIONID value
3. Update your environment variable
4. Retry the search

## Contributing

To extend the search functionality:

1. **Add New Search Parameters**: Update the `_build_search_payload` method in `WeldCountySearcher`
2. **Enhance Data Extraction**: Modify the `_parse_search_results` method to extract additional fields
3. **Add New Commands**: Extend the CLI with additional search commands
4. **Improve Error Handling**: Add specific error cases and recovery strategies

## Technical Notes

- The search uses the same endpoints as the Weld County website
- Results are parsed from HTML using BeautifulSoup
- Session management is handled automatically
- All requests include proper headers to mimic browser behavior
- Rate limiting is not implemented - use responsibly 