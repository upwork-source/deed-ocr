"""Excel export utilities for Weld County search results."""

import pandas as pd
from pathlib import Path
from typing import List, Dict, Any, Union


def export_weld_results_to_excel(results: List[Dict[str, Any]], 
                                output_path: Union[str, Path],
                                include_download_links: bool = False) -> str:
    """
    Export Weld County search results to Excel format.
    
    This function converts JSON search results to Excel format matching the 
    "weld county search.csv" template structure:
    - Grantors: All grantor names combined in one cell (semicolon-separated)
    - Rec. No: Recording/Instrument number
    - Grantees: All grantee names combined in one cell (semicolon-separated)
    - Type of Instrument: Document type
    - Legal Descriptions: Legal description text
    - MI% Grantee: Empty (for manual entry)
    - MI% Grantor: Empty (for manual entry)
    - Examiner Notes: Notes field
    
    Creates one row per search result with all grantors and grantees
    combined in their respective columns.
    
    Args:
        results: List of dictionaries from Weld County search
        output_path: Path where Excel file should be saved
        include_download_links: Whether to include download links as additional column
        
    Returns:
        str: Path to the created Excel file
        
    Example:
        results = [
            {
                "instrument_number": "4977647",
                "document_type": "OIL & GAS LEASE", 
                "recording_date": "08/20/2024",
                "grantors": ["WICKSTROM DONALD L", "WICKSTROM PATRICIA R"],
                "grantees": ["PRH HOLDINGS LLC"],
                "legal_description": "Section: 26 Township: 7 Range: 60 SEE RECORD",
                "notes": "",
                "download_link": "https://..."
            }
        ]
        export_weld_results_to_excel(results, "output.xlsx")
    """
    if not results:
        # Create empty Excel with headers
        df = pd.DataFrame(columns=[
            "Grantors", "Rec. No", "Grantees", "Type of Instrument", 
            "Legal Descriptions", "MI% Grantee", "MI% Grantor", "Examiner Notes"
        ])
    else:
        # Convert results to Excel format
        excel_data = []
        
        for result in results:
            # Get grantors and grantees as lists
            grantors = result.get('grantors', [])
            if not isinstance(grantors, list):
                grantors = [str(grantors)] if grantors else [""]
            else:
                grantors = [str(g).strip() for g in grantors if g and str(g).strip()]
            
            grantees = result.get('grantees', [])
            if not isinstance(grantees, list):
                grantees = [str(grantees)] if grantees else [""]
            else:
                grantees = [str(g).strip() for g in grantees if g and str(g).strip()]
            
            # Ensure we have at least empty strings if no grantors/grantees
            if not grantors:
                grantors = [""]
            if not grantees:
                grantees = [""]
            
            # Create one row with all grantors and grantees combined
            # Join multiple grantors/grantees with semicolon separator
            combined_grantors = "\n".join(grantors) if grantors != [""] else ""
            combined_grantees = "\n".join(grantees) if grantees != [""] else ""
            
            # Build row data
            row_data = {
                "Grantors": combined_grantors,
                "Rec. No": result.get('instrument_number', ''),
                "Grantees": combined_grantees,
                "Type of Instrument": result.get('document_type', ''),
                "Legal Descriptions": result.get('legal_description', ''),
                "MI% Grantee": "",  # Empty for manual entry
                "MI% Grantor": "",  # Empty for manual entry
                "Examiner Notes": result.get('notes', '')
            }
            
            # Add download link if requested
            if include_download_links:
                row_data["Download Link"] = result.get('download_link', '')
            
            excel_data.append(row_data)
        
        # Create DataFrame
        df = pd.DataFrame(excel_data)
    
    # Ensure output path has .xlsx extension
    output_path = Path(output_path)
    if output_path.suffix.lower() not in ['.xlsx', '.xls']:
        output_path = output_path.with_suffix('.xlsx')
    
    # Create parent directories if they don't exist
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Write to Excel with formatting
    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Weld County Search Results', index=False)
        
        # Get the workbook and worksheet to apply formatting
        workbook = writer.book
        worksheet = writer.sheets['Weld County Search Results']
        
        # Auto-adjust column widths
        for column in worksheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            
            # Set reasonable column width limits
            adjusted_width = min(max(max_length + 2, 10), 50)
            worksheet.column_dimensions[column_letter].width = adjusted_width
        
        # Make header row bold
        from openpyxl.styles import Font
        header_font = Font(bold=True)
        for cell in worksheet[1]:
            cell.font = header_font
    
    return str(output_path)


def export_csv_format(results: List[Dict[str, Any]], 
                     output_path: Union[str, Path]) -> str:
    """
    Export results in CSV format matching the sample format.
    
    Args:
        results: List of dictionaries from Weld County search
        output_path: Path where CSV file should be saved
        
    Returns:
        str: Path to the created CSV file
    """
    # Ensure output path has .csv extension
    output_path = Path(output_path)
    if output_path.suffix.lower() != '.csv':
        output_path = output_path.with_suffix('.csv')
    
    # Create parent directories if they don't exist
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    if not results:
        # Create empty CSV with headers
        df = pd.DataFrame(columns=[
            "Grantors", "Rec. No", "Grantees", "Type of Instrument", 
            "Legal Descriptions", "MI% Grantee", "MI% Grantor", "Examiner Notes"
        ])
    else:
        # Convert results to CSV format (same logic as Excel)
        excel_data = []
        
        for result in results:
            # Get grantors and grantees as lists
            grantors = result.get('grantors', [])
            if not isinstance(grantors, list):
                grantors = [str(grantors)] if grantors else [""]
            else:
                grantors = [str(g).strip() for g in grantors if g and str(g).strip()]
            
            grantees = result.get('grantees', [])
            if not isinstance(grantees, list):
                grantees = [str(grantees)] if grantees else [""]
            else:
                grantees = [str(g).strip() for g in grantees if g and str(g).strip()]
            
            # Ensure we have at least empty strings if no grantors/grantees
            if not grantors:
                grantors = [""]
            if not grantees:
                grantees = [""]
            
            # Create one row with all grantors and grantees combined
            # Join multiple grantors/grantees with semicolon separator
            combined_grantors = "\n".join(grantors) if grantors != [""] else ""
            combined_grantees = "\n".join(grantees) if grantees != [""] else ""
            
            # Build row data
            row_data = {
                "Grantors": combined_grantors,
                "Rec. No": result.get('instrument_number', ''),
                "Grantees": combined_grantees,
                "Type of Instrument": result.get('document_type', ''),
                "Legal Descriptions": result.get('legal_description', ''),
                "MI% Grantee": "",  # Empty for manual entry
                "MI% Grantor": "",  # Empty for manual entry
                "Examiner Notes": result.get('notes', '')
            }
            
            excel_data.append(row_data)
        
        # Create DataFrame
        df = pd.DataFrame(excel_data)
    
    # Write to CSV with semicolon delimiter to match the sample format
    df.to_csv(output_path, index=False, sep=';', encoding='utf-8')
    
    return str(output_path)
