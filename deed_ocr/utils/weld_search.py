"""
Weld County Recorder Search Module

This module provides functionality to search the Weld County Recorder's office
database and return structured JSON data from search results.
"""

import os
import time
import json
from typing import Dict, List, Optional, Any
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv(override=True)


class WeldCountySearchError(Exception):
    """Custom exception for Weld County search errors"""
    pass


class WeldCountySearcher:
    """
    A class to handle searches against the Weld County Recorder's office database.
    """
    
    BASE_URL = "https://weldrecorder.weldgov.com"
    SEARCH_URL = f"{BASE_URL}/web/searchPost/DOCSEARCH524S12"
    RESULTS_URL = f"{BASE_URL}/web/searchResults/DOCSEARCH524S12"
    
    def __init__(self, jsessionid: Optional[str] = None):
        """
        Initialize the WeldCountySearcher.
        
        Args:
            jsessionid: Optional session ID. If not provided, will try to get from environment.
        """
        self.session = requests.Session()
        self.jsessionid = jsessionid or os.getenv('WELD_JSESSIONID')
        
        if not self.jsessionid:
            raise WeldCountySearchError(
                "JSESSIONID is required. Set WELD_JSESSIONID environment variable or pass it directly."
            )
        
        self._setup_session()
    
    def _setup_session(self):
        """Setup the session with cookies and headers"""
        self.session.cookies.update({
            "disclaimerAccepted": "true",
            "JSESSIONID": self.jsessionid
        })
        
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/138.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Origin": self.BASE_URL,
            "Referer": f"{self.BASE_URL}/web/search/DOCSEARCH524S12",
            "X-Requested-With": "XMLHttpRequest",
            "ajaxRequest": "true"
        }
    
    def _build_search_payload(self, search_params: Dict[str, Any]) -> Dict[str, str]:
        """
        Build the search payload with default values and user-provided parameters.
        
        Args:
            search_params: Dictionary of search parameters
            
        Returns:
            Complete payload dictionary
        """
        # Default payload structure
        default_payload = {
            "field_DocumentNumberID": "",
            "field_RecordingDateID_DOT_StartDate": "",
            "field_RecordingDateID_DOT_EndDate": "",
            "field_BothNamesID-containsInput": "Contains Any",
            "field_BothNamesID": "",
            "field_GrantorID-holderInput": "",
            "field_GrantorID-holderValue": "",
            "field_GrantorID-containsInput": "Contains Any",
            "field_GrantorID": "",
            "field_GranteeID-containsInput": "Contains Any",
            "field_GranteeID": "",
            "field_PlattedLegalID_DOT_Subdivision-containsInput": "Contains Any",
            "field_PlattedLegalID_DOT_Subdivision": "",
            "field_PlattedLegalID_DOT_Lot": "",
            "field_PlattedLegalID_DOT_Block": "",
            "field_PlattedLegalID_DOT_Tract": "",
            "field_PlattedLegalID_DOT_Unit": "",
            "field_PLSSLegalID_DOT_Tract": "",
            "field_PLSSLegalID_DOT_Section": "",
            "field_PLSSLegalID_DOT_Township": "",
            "field_PLSSLegalID_DOT_Range": "",
            "field_LegalRemarksID": "",
            "field_BookPageID_DOT_Book": "",
            "field_BookPageID_DOT_Page": "",
            "field_selfservice_documentTypes-containsInput": "Contains Any",
            "field_selfservice_documentTypes": "",
            "field_UseAdvancedSearch": ""
        }
        
        # Update with user-provided parameters
        for key, value in search_params.items():
            if key in default_payload:
                default_payload[key] = str(value)
            else:
                # Allow additional fields that might be added in the future
                default_payload[key] = str(value)
        
        return default_payload
    
    def _extract_column_data(self, item_soup, header_text: str) -> List[str]:
        """
        Extract data from a specific column in search results.
        
        Args:
            item_soup: BeautifulSoup object for a search result item
            header_text: The header text to search for (e.g., "Grantor")
            
        Returns:
            List of extracted text values
        """
        columns = item_soup.find_all('ul', class_='selfServiceSearchResultColumn')
        data_list = []
        
        for col in columns:
            first_li = col.find('li', recursive=False)
            if first_li and header_text in first_li.get_text():
                list_items = col.find_all('li')
                for li in list_items[1:]:  # Skip the header li
                    bold_tag = li.find('b')
                    if bold_tag:
                        data_list.append(bold_tag.get_text(strip=True))
                break
        
        return data_list
    
    def _extract_detailed_grantees(self, download_link: str) -> List[str]:
        """
        Extract detailed grantee information from the document detail page.
        This includes both visible and hidden grantees.
        
        Args:
            download_link: The download link to the document detail page
            
        Returns:
            List of unique grantee names
        """
        
        try:
            # Fetch the document detail page using the same session and headers pattern as download_pdf
            doc_headers = {
                "User-Agent": self.headers["User-Agent"],
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": self.headers["Referer"],
                "X-Requested-With": "XMLHttpRequest",
                "ajaxRequest": "true"
            }
            
            response = self.session.get(download_link, headers=doc_headers, timeout=30)
            response.raise_for_status()
            
            # Parse the HTML
            soup = BeautifulSoup(response.text, 'html.parser')
            grantees = []
            
            # Find the grantee section
            # Look for the GRANTEE: label and extract all list items after it
            for strong_tag in soup.find_all('strong'):
                if 'GRANTEE:' in strong_tag.get_text().upper():
                    
                    # The structure is: <div><strong>GRANTEE:</strong></div><div><ul>...</ul></div>
                    # So we need to find the parent div of the strong tag, then look for the next sibling div
                    parent_div = strong_tag.parent
                    while parent_div and parent_div.name != 'div':
                        parent_div = parent_div.parent
                    
                    #print(f"Parent div: {parent_div}")
                    
                    if parent_div:
                        # Look for the next sibling div that contains the ul
                        next_sibling = parent_div.find_next_sibling('div')
                        #print(f"Next sibling div: {next_sibling}")
                        
                        if next_sibling:
                            ul_tag = next_sibling.find('ul', class_='ui-unbulleted-list')
                        else:
                            # Fallback: look within the same parent container
                            ul_tag = parent_div.find('ul', class_='ui-unbulleted-list')
                        
                        #print(f"Found ul tag: {ul_tag}")
                        
                        if ul_tag:
                            # Extract all li items (both visible and hidden)
                            all_lis = ul_tag.find_all('li')
                            #print(f"Found {len(all_lis)} li items")
                            
                            for i, li in enumerate(all_lis):
                                #print(f"Li {i}: {li}")
                                
                                # Skip the "Show More..." link
                                if li.find('a') and 'showSiblings' in li.get_text():
                                    print(f"Skipping 'Show More' link: {li}")
                                    continue
                                
                                text = li.get_text(strip=True)
                                #print(f"Extracted text: '{text}'")
                                if text and text not in grantees:
                                    grantees.append(text)

                            break
                    
                    # Alternative approach: look in the broader container
                    if not grantees:
                        #print("No grantees found, trying broader search...")
                        # Find the parent td or larger container
                        broader_parent = strong_tag.parent
                        while broader_parent and broader_parent.name not in ['td', 'table']:
                            broader_parent = broader_parent.parent
                        
                        #print(f"Broader parent: {broader_parent}")
                        
                        if broader_parent:
                            ul_tag = broader_parent.find('ul', class_='ui-unbulleted-list')
                            #print(f"UL in broader parent: {ul_tag}")
                            
                            if ul_tag:
                                # Extract all li items (both visible and hidden)
                                for li in ul_tag.find_all('li'):
                                    # Skip the "Show More..." link
                                    if li.find('a') and 'showSiblings' in li.get_text():
                                        continue
                                    
                                    text = li.get_text(strip=True)
                                    if text and text not in grantees:
                                        grantees.append(text)
                    break
            #remove "Show More..." in grantees
            grantees = [grantee for grantee in grantees if "Show More..." not in grantee]
            return grantees
            
        except Exception as e:
            # If we can't fetch detailed grantees, return empty list
            # The original grantees from search results will still be used
            print(f"Warning: Could not fetch detailed grantees from {download_link}: {e}")
            return []
    
    def _parse_search_results(self, html_content: str, 
                              fetch_detailed_grantees: bool = True) -> List[Dict[str, Any]]:
        """
        Parse the HTML content and extract structured data.
        
        Args:
            html_content: HTML content from search results
            fetch_detailed_grantees: If True, fetch additional grantees from document detail pages
            
        Returns:
            List of dictionaries containing search result data
        """
        soup = BeautifulSoup(html_content, 'html.parser')
        records_list = []
        
        search_results = soup.find_all('li', class_='ss-search-row')
        
        for item in search_results:
            record = {}
            
            # Extract header information (Instrument Number, Document Type, Recording Date)
            header_h1 = item.find('h1')
            if header_h1:
                header_text = header_h1.get_text(strip=True)
                parts = [p.strip() for p in header_text.split('•')]
                
                if len(parts) >= 3:
                    record['instrument_number'] = parts[0]
                    record['document_type'] = parts[1]
                    record['recording_date'] = parts[2].split(' ')[0]  # Get just the date part
                    record['recording_date_full'] = parts[2]
                else:
                    record['instrument_number'] = None
                    record['document_type'] = None
                    record['recording_date'] = None
                    record['recording_date_full'] = None
            else:
                record['instrument_number'] = None
                record['document_type'] = None
                record['recording_date'] = None
                record['recording_date_full'] = None
            
            # Extract additional data columns
            record['grantors'] = self._extract_column_data(item, 'Grantor')
            initial_grantees = self._extract_column_data(item, 'Grantee')
            
            # Extract and combine legal description
            legal_parts = self._extract_column_data(item, 'Legal')
            record['legal_description'] = ' '.join(legal_parts).strip()
            
            # Extract notes
            notes_parts = self._extract_column_data(item, 'Notes')
            record['notes'] = ' '.join(notes_parts).strip()
            
            # Extract download link
            link_tag = item.find('a', class_='mdi-note-text', title='View Document')
            if link_tag and 'href' in link_tag.attrs:
                record['download_link'] = f"{self.BASE_URL}{link_tag['href']}"
            else:
                record['download_link'] = None
            
            # Get detailed grantees from document detail page if requested and download link exists
            if fetch_detailed_grantees and record['download_link']:
                try:
                    detailed_grantees = self._extract_detailed_grantees(record['download_link'])
                    
                    # Combine initial grantees with detailed grantees and ensure uniqueness
                    all_grantees = initial_grantees.copy()
                    for grantee in detailed_grantees:
                        if grantee not in all_grantees:
                            all_grantees.append(grantee)
                    
                    record['grantees'] = all_grantees
                except Exception as e:
                    # If detailed extraction fails, use initial grantees
                    print(f"Warning: Failed to extract detailed grantees for {record.get('instrument_number', 'unknown')}: {e}")
                    record['grantees'] = initial_grantees
            else:
                record['grantees'] = initial_grantees
            
            records_list.append(record)
    
        
        return records_list
    
    def search(self, search_params: Dict[str, Any], page: int = 1, 
               fetch_detailed_grantees: bool = False) -> List[Dict[str, Any]]:
        """
        Perform a search and return structured JSON data.
        
        Args:
            search_params: Dictionary of search parameters. Supported keys include:
                - field_DocumentNumberID: Document number to search for
                - field_RecordingDateID_DOT_StartDate: Start date (MM/DD/YYYY format)
                - field_RecordingDateID_DOT_EndDate: End date (MM/DD/YYYY format)
                - field_GrantorID-holderInput: Grantor name
                - field_GrantorID-holderValue: Grantor value
                - field_GranteeID: Grantee name
                - And other fields as defined in the payload structure
            page: Page number for results (default: 1)
            fetch_detailed_grantees: If True, fetch additional grantees from document detail pages.
                This includes hidden grantees but makes additional HTTP requests and slows down the search.
            
        Returns:
            List of dictionaries containing search result data
            
        Raises:
            WeldCountySearchError: If the search fails
        """
        try:
            # Build and execute search
            payload = self._build_search_payload(search_params)
            
            
            # Perform the search POST request
            search_response = self.session.post(
                self.SEARCH_URL, 
                headers=self.headers, 
                data=payload, 
                timeout=30
            )
            search_response.raise_for_status()
            
            # Get search results
            timestamp_ms = int(time.time() * 1000)
            results_params = {
                "page": page,
                "_": timestamp_ms
            }
            
            results_headers = {
                "User-Agent": self.headers["User-Agent"],
                "Accept": "*/*",
                "Referer": self.headers["Referer"],
                "X-Requested-With": "XMLHttpRequest",
                "ajaxRequest": "true"
            }
            
            results_response = self.session.get(
                self.RESULTS_URL,
                headers=results_headers,
                params=results_params,
                timeout=30
            )
            results_response.raise_for_status()
            
            # Parse and return results
            
            return self._parse_search_results(results_response.text, fetch_detailed_grantees)
            
        except requests.RequestException as e:
            raise WeldCountySearchError(f"Request failed: {str(e)}")
        except Exception as e:
            raise WeldCountySearchError(f"Search failed: {str(e)}")

    def download_pdf(self, download_link: str, output_dir: str = ".", 
                    custom_filename: Optional[str] = None) -> str:
        """
        Download a PDF document from a Weld County download link.
        
        Args:
            download_link: The download link from search results
            output_dir: Directory to save the PDF (default: current directory)
            custom_filename: Optional custom filename (without extension)
            
        Returns:
            Path to the downloaded PDF file
            
        Raises:
            WeldCountySearchError: If the download fails
        """
        try:
            # First, get the document page to extract the PDF.js URL
            doc_headers = {
                "User-Agent": self.headers["User-Agent"],
                "Accept": "*/*",
                "Referer": self.headers["Referer"],
                "X-Requested-With": "XMLHttpRequest",
                "ajaxRequest": "true"
            }
            
            doc_response = self.session.get(download_link, headers=doc_headers, timeout=30)
            doc_response.raise_for_status()
            
            # Parse the HTML to find the PDF.js URL
            soup = BeautifulSoup(doc_response.text, 'html.parser')
            pdf_js_url = None
            
            for script in soup.find_all('script'):
                if 'selfservice.document.pdfJsUrl' in script.text:
                    # Extract the URL from the JavaScript
                    script_text = script.text
                    start_marker = 'selfservice.document.pdfJsUrl = '
                    if start_marker in script_text:
                        url_part = script_text.split(start_marker)[1].split(';')[0].strip('"\'')
                        pdf_js_url = url_part
                        break
            
            if not pdf_js_url:
                raise WeldCountySearchError("PDF.js URL not found in the document page")
            
            # Convert PDF.js URL to actual PDF download URL
            pdf_url = f"{self.BASE_URL}{pdf_js_url}".replace("/document-image-pdfjs/", "/document-image-pdf/")
            
            # Determine the filename
            if custom_filename:
                pdf_filename = f"{custom_filename}.pdf"
            else:
                # Extract filename from URL or use a default based on the document
                url_filename = pdf_url.split("/")[-1].split("?")[0]
                if url_filename and url_filename.endswith('.pdf'):
                    pdf_filename = url_filename
                else:
                    # Extract document ID from the original download link for fallback filename
                    doc_id = download_link.split('/')[-1].split('?')[0]
                    pdf_filename = f"{doc_id}.pdf"
            
            # Ensure output directory exists
            output_path = Path(output_dir)
            output_path.mkdir(parents=True, exist_ok=True)
            
            # Full path for the PDF file
            pdf_file_path = output_path / pdf_filename
            
            # Download the PDF
            pdf_headers = {
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://weldrecorder.weldgov.com/web/resources/pdfjs/web/tylerPdfJsViewer.html"
            }
            
            pdf_response = self.session.get(pdf_url, headers=pdf_headers, timeout=60)
            pdf_response.raise_for_status()
            
            # Save the PDF file
            with open(pdf_file_path, "wb") as f:
                f.write(pdf_response.content)
            
            return str(pdf_file_path)
            
        except requests.RequestException as e:
            raise WeldCountySearchError(f"PDF download request failed: {str(e)}")
        except Exception as e:
            raise WeldCountySearchError(f"PDF download failed: {str(e)}")

    def download_all_pdfs(self, search_results: List[Dict[str, Any]], 
                         output_dir: str = ".", 
                         use_instrument_numbers: bool = True) -> List[str]:
        """
        Download all PDFs from a list of search results.
        
        Args:
            search_results: List of search results from the search() method
            output_dir: Directory to save PDFs (default: current directory)
            use_instrument_numbers: If True, use instrument numbers as filenames
            
        Returns:
            List of paths to downloaded PDF files
            
        Raises:
            WeldCountySearchError: If any download fails
        """
        downloaded_files = []
        
        for i, result in enumerate(search_results):
            download_link = result.get('download_link')
            if not download_link:
                print(f"Skipping result {i+1}: No download link available")
                continue
            
            try:
                # Use instrument number as filename if available and requested
                filename = None
                if use_instrument_numbers and result.get('instrument_number'):
                    filename = result['instrument_number']
                
                pdf_path = self.download_pdf(download_link, output_dir, filename)
                downloaded_files.append(pdf_path)
                print(f"Downloaded: {pdf_path}")
                
                # Small delay to be respectful to the server
                time.sleep(1)
                
            except WeldCountySearchError as e:
                print(f"Failed to download PDF for result {i+1}: {e}")
                # Continue with other downloads instead of failing completely
                continue
        
        return downloaded_files

    def filter_results_by_doc_types(self, results: List[Dict[str, Any]], 
                                   filter_type: str = "none") -> List[Dict[str, Any]]:
        """
        Filter search results by document types.
        
        Args:
            results: List of search results to filter
            filter_type: Type of filtering to apply:
                - "none": No filtering (return all results)
                - "Conveyance_docs": Filter to include only legal documents (deeds, orders, etc.)
                - "ogls": Filter to include only Oil & Gas Leases
                - "both": Include both legal documents and OGLs
                
        Returns:
            Filtered list of search results
        """
        if filter_type == "none" or not results:
            return results
        
        try:
            # Import the document type lists
            from deed_ocr.utils.list_docs import list_doc, OGLs
            
            # Determine which document types to include
            allowed_doc_types = []
            if filter_type == "Conveyance_docs":
                allowed_doc_types = [doc_type.upper() for doc_type in list_doc]
            elif filter_type == "ogls":
                allowed_doc_types = [doc_type.upper() for doc_type in OGLs]
            elif filter_type == "both":
                allowed_doc_types = [doc_type.upper() for doc_type in list_doc + OGLs]
            else:
                # Invalid filter type, return all results
                return results
            
            # Filter results by document type
            filtered_results = []
            for result in results:
                doc_type = result.get('document_type', '').upper().strip()
                if doc_type in allowed_doc_types:
                    filtered_results.append(result)
            
            return filtered_results
            
        except ImportError:
            # If list_docs module is not available, return all results
            print("Warning: Could not import document type lists for filtering")
            return results


def search_weld_records(search_params: Dict[str, Any], 
                       jsessionid: Optional[str] = None,
                       page: int = 1,
                       fetch_detailed_grantees: bool = True,
                       filter_doc_types: str = "none") -> List[Dict[str, Any]]:
    """
    Convenience function to search Weld County records.
    
    Args:
        search_params: Dictionary of search parameters
        jsessionid: Optional session ID (will use environment variable if not provided)
        page: Page number for results (default: 1)
        fetch_detailed_grantees: If True, fetch additional grantees from document detail pages
        filter_doc_types: Filter results by document types ("none", "Conveyance_docs", "ogls", "both")
        
    Returns:
        List of dictionaries containing search result data
        
    Example:
        # Search by document number
        results = search_weld_records({
            "field_DocumentNumberID": "4977647"
        })
        
        # Search by grantor and date range with detailed grantees and filter for legal docs only
        results = search_weld_records({
            "field_GrantorID-holderInput": "WICKSTROM DONALD L",
            "field_GrantorID-holderValue": "WICKSTROM DONALD L",
            "field_RecordingDateID_DOT_StartDate": "12/12/2002"
        }, fetch_detailed_grantees=True, filter_doc_types="Conveyance_docs")
    """
    searcher = WeldCountySearcher(jsessionid)
    results = searcher.search(search_params, page, fetch_detailed_grantees)
    
    # Apply filtering if requested
    if filter_doc_types != "none":
        results = searcher.filter_results_by_doc_types(results, filter_doc_types)
    
    return results


def download_weld_pdf(download_link: str, output_dir: str = ".", 
                     custom_filename: Optional[str] = None,
                     jsessionid: Optional[str] = None) -> str:
    """
    Convenience function to download a single PDF from Weld County.
    
    Args:
        download_link: The download link from search results
        output_dir: Directory to save the PDF (default: current directory)
        custom_filename: Optional custom filename (without extension)
        jsessionid: Optional session ID (will use environment variable if not provided)
        
    Returns:
        Path to the downloaded PDF file
        
    Example:
        # Download a PDF with custom filename
        pdf_path = download_weld_pdf(
            "https://weldrecorder.weldgov.com/web/document/DOC788S4723?search=DOCSEARCH524S12",
            output_dir="./downloads",
            custom_filename="my_document"
        )
    """
    searcher = WeldCountySearcher(jsessionid)
    return searcher.download_pdf(download_link, output_dir, custom_filename)


if __name__ == "__main__":
    # Example usage
    try:
        # Example search by grantor
        search_params = {
            "field_GrantorID-holderInput": "HEISER WILLIAM",
            "field_GrantorID-holderValue": "HEISER WILLIAM",
            "field_RecordingDateID_DOT_StartDate": "10/20/2022"
        }
        
        # Search with detailed grantees to get complete grantee information
        results = search_weld_records(search_params, fetch_detailed_grantees=True)
        print("Search Results:")
        print(json.dumps(results, indent=2))
        
        # Example: Download PDFs from search results
        if results:
            print(f"\nFound {len(results)} results. Downloading PDFs...")
            
            # Create a searcher instance for downloading
            searcher = WeldCountySearcher()
            
            # Download all PDFs to a 'downloads' directory
            downloaded_files = searcher.download_all_pdfs(
                results, 
                output_dir="./downloads",
                use_instrument_numbers=True
            )
            
            print(f"Successfully downloaded {len(downloaded_files)} PDFs:")
            for file_path in downloaded_files:
                print(f"  - {file_path}")
        else:
            print("No results found to download.")
        
    except WeldCountySearchError as e:
        print(f"Operation failed: {e}") 