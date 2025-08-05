"""Gemini AI OCR Engine for deed document processing."""

import base64
import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, Any, Optional
from google import genai
from google.genai import types
import json_repair

logger = logging.getLogger(__name__)


class GeminiOCRError(Exception):
    """Custom exception for Gemini OCR errors."""
    def __init__(self, message: str, error_type: str = "unknown", original_error: Exception = None):
        super().__init__(message)
        self.error_type = error_type
        self.original_error = original_error


class GeminiOCREngine:
    """OCR Engine using Google Gemini AI for deed document processing."""
    
    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", max_retries: int = 3, retry_delay: float = 2.0):
        """
        Initialize Gemini OCR Engine.
        
        Args:
            api_key: Google AI API key
            model: Gemini model to use
            max_retries: Maximum number of retries for failed operations
            retry_delay: Delay between retries in seconds
        """
        self.api_key = api_key
        self.model = model
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        
        try:
            self.client = genai.Client(api_key=api_key)
        except Exception as e:
            raise GeminiOCRError(f"Failed to initialize Gemini client: {str(e)}", "initialization", e)
        
    def _handle_api_error(self, error: Exception, operation: str) -> Dict[str, str]:
        """
        Handle and categorize Gemini API errors.
        
        Args:
            error: The exception that occurred
            operation: Description of the operation that failed
            
        Returns:
            Dictionary with error information
        """
        error_info = {
            "operation": operation,
            "error_message": str(error),
            "error_type": "unknown",
            "retry_recommended": False
        }
        
        error_str = str(error).lower()
        
        # Categorize common errors
        if "timeout" in error_str or "timed out" in error_str:
            error_info["error_type"] = "timeout"
            error_info["retry_recommended"] = True
        elif "rate limit" in error_str or "quota" in error_str or "resource_exhausted" in error_str:
            error_info["error_type"] = "rate_limit"
            error_info["retry_recommended"] = True
        elif "network" in error_str or "connection" in error_str or "unreachable" in error_str:
            error_info["error_type"] = "network"
            error_info["retry_recommended"] = True
        elif "api key" in error_str or "authentication" in error_str or "unauthorized" in error_str:
            error_info["error_type"] = "authentication"
            error_info["retry_recommended"] = False
        elif "not found" in error_str or "404" in error_str:
            error_info["error_type"] = "not_found"
            error_info["retry_recommended"] = False
            if "model" in error_str:
                error_info["error_type"] = "model_not_found"
        elif "internal server error" in error_str or "500" in error_str or "internal_error" in error_str:
            error_info["error_type"] = "server_error"
            error_info["retry_recommended"] = True
        elif "json" in error_str and ("parse" in error_str or "decode" in error_str):
            error_info["error_type"] = "json_parsing"
            error_info["retry_recommended"] = True
        elif "content_filter" in error_str or "safety" in error_str:
            error_info["error_type"] = "content_filter"
            error_info["retry_recommended"] = False
        elif "invalid_argument" in error_str:
            error_info["error_type"] = "invalid_argument"
            error_info["retry_recommended"] = False
        else:
            error_info["retry_recommended"] = True  # Default to retry for unknown errors
            
        return error_info
    
    def _retry_operation(self, operation_func, *args, **kwargs):
        """
        Retry an operation with exponential backoff.
        
        Args:
            operation_func: Function to retry
            *args: Arguments for the function
            **kwargs: Keyword arguments for the function
            
        Returns:
            Result of the operation
            
        Raises:
            The last exception if all retries fail
        """
        last_error = None
        
        for attempt in range(self.max_retries + 1):
            try:
                return operation_func(*args, **kwargs)
            except Exception as e:
                last_error = e
                error_info = self._handle_api_error(e, operation_func.__name__)
                
                if attempt < self.max_retries and error_info["retry_recommended"]:
                    delay = self.retry_delay * (2 ** attempt)  # Exponential backoff
                    logger.warning(f"Gemini API attempt {attempt + 1} failed: {error_info['error_message']}. "
                                 f"Retrying in {delay} seconds...")
                    time.sleep(delay)
                else:
                    break
        
        raise last_error
    
    def _safe_generate_content(self, contents, config):
        """
        Safely generate content with proper error handling.
        
        Args:
            contents: Content to send to Gemini
            config: Generation configuration
            
        Returns:
            Generated response
        """
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
            return response
        except Exception as e:
            error_info = self._handle_api_error(e, "generate_content")
            logger.error(f"Gemini API error: {error_info}")
            raise GeminiOCRError(f"Gemini API call failed: {str(e)}", error_info["error_type"], e)
    
    def _parse_json_response(self, response_text: str, fallback_structure: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Parse JSON response with fallback handling.
        
        Args:
            response_text: Raw response text from API
            fallback_structure: Fallback structure if parsing fails
            
        Returns:
            Parsed JSON or fallback structure
        """
        try:
            return json.loads(response_text)
        except json.JSONDecodeError as json_error:
            logger.error(f"JSON parsing error: {json_error}")
            logger.error(f"Attempting to repair JSON...")
            
            try:
                result = json_repair.loads(response_text)
                logger.info("Successfully parsed JSON after repair")
                return result
            except Exception as repair_error:
                logger.error(f"JSON repair failed: {repair_error}")
                
                # Return fallback structure with error info
                fallback = fallback_structure or {
                    "full_text": "",
                    "legal_description_block": [],
                    "details": {}
                }
                fallback.update({
                    "error": "JSON parsing failed",
                    "json_error": str(json_error),
                    "repair_error": str(repair_error),
                    "raw_response": response_text[:500] + "..." if len(response_text) > 500 else response_text
                })
                return fallback
        
    def extract_from_image(self, base64_image: str) -> Dict[str, Any]:
        """
        Extract structured data from a deed image using Gemini AI.
        
        Args:
            base64_image: Base64 encoded image data
            
        Returns:
            Dictionary containing extracted text, legal description, and details
        """
        try:
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(
                            mime_type="image/png",
                            data=base64.b64decode(base64_image),
                        ),
                        types.Part.from_text(text="""Extract and structure information from legal property document PDF images.

Task: Analyze the provided legal property document image and extract all relevant information into the specified JSON format.

Output Format:
{
   "full_text":"<Complete verbatim extracted text from the document image>",
   "legal_description_block":[
      "<Full legal property descriptions including metes and bounds, lot/block references, and any survey information>"
   ],
   "details":{
      "document_type":"<Primary document category (e.g., Deed, Decree, Stipulation, OGL(Oil and Gas Lease))>",
      "document_subtype":"<Specific document type (e.g., Warranty Deed, Quitclaim Deed, Mineral Deed, Oil & Gas Lease, Decree of Heirship, Quiet Title Decree)>",
      "parties":{
         "<party_type_1>":[
           {"name":"<Name of the party>", "address":"<Address of the party if any>"},// if there are multiple parties in the same role, include all in the array
         ],
         "<party_type_2>":[
            {"name":"<Name of the party>", "address":"<Address of the party if any>"},// if there are multiple parties in the same role, include all in the array
         ],
         "<additional_party_types>":[
            {"name":"<Name of the additional party>", "address":"<Address of the additional party if any>"},// if there are multiple parties in the same role, include all in the array
         ]
      },
      "TRS":[
         "<Township/Range/Section reference 1, e.g., T2N R3W S14>",
         "<Township/Range/Section reference 2>"
      ],
      "<other relevant fields>":"<values>"
   }
}

Instructions:
1. Extract ALL text exactly as it appears in the document for "full_text"
2. Identify and extract complete legal descriptions, including all survey details
3. Use None or empty String for any fields not present in the document
4. Maintain original spelling and capitalization for names
5. If multiple properties are described, include all in the respective arrays
6. Add any document-specific fields not covered above as "<other relevant fields>"

Party Type Guidelines:
- For DEEDS: Use "grantor" and "grantee"
- For LEASES: Use "lessor" and "lessee"
- For DECREES:  Use "plaintiff" and "defendant"
- For STIPULATION: Use "Stipulating_Party_1", "Stipulating_Party_2" so on
- For OTHER DOCUMENTS: Use the party designations as they appear in the document"""),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            
            response = self._retry_operation(self._safe_generate_content, contents, generate_content_config)
            
            # Log token usage
            token_usage = {}
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = response.usage_metadata.prompt_token_count
                output_tokens = response.usage_metadata.candidates_token_count
                total_tokens = response.usage_metadata.total_token_count
                token_usage = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                logger.info(f"Token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            # Parse JSON response
            result = self._parse_json_response(response.text)
            result["token_usage"] = token_usage
            logger.info("Successfully extracted data from image using Gemini AI")
            return result
            
        except GeminiOCRError:
            raise  # Re-raise our custom errors
        except Exception as e:
            error_info = self._handle_api_error(e, "extract_from_image")
            logger.error(f"Unexpected error in extract_from_image: {str(e)}")
            raise GeminiOCRError(f"Failed to extract data from image: {str(e)}", error_info["error_type"], e)
            
    def process_image_bytes(self, image_bytes: bytes, mime_type: str = "image/png") -> Dict[str, Any]:
        """
        Process image bytes directly without base64 encoding.
        
        Args:
            image_bytes: Raw image bytes
            mime_type: MIME type of the image
            
        Returns:
            Dictionary containing extracted text, legal description, and details
        """
        try:
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(
                            mime_type=mime_type,
                            data=image_bytes,
                        ),
                        types.Part.from_text(text="""Extract and structure information from legal property  document PDF images.

Task: Analyze the provided legal property document image and extract all relevant information into the specified JSON format.

Output Format:
{
   "full_text":"<Complete verbatim extracted text from the document image>",
   "legal_description_block":[
      "<Full legal property descriptions including metes and bounds, lot/block references, and any survey information>"
   ],
   "details":{
      "document_type":"<Primary document category (e.g., Deed, Decree, Stipulation, Lease)>",
      "document_subtype":"<Specific document type (e.g., Warranty Deed, Quitclaim Deed, Mineral Deed, Oil & Gas Lease, Decree of Heirship, Quiet Title Decree)>",
      "parties":{
         "<party_type_1>":[
            "<Names of parties in this role>"
         ],
         "<party_type_2>":[
            "<Names of parties in this role>"
         ],
         "<additional_party_types>":[
            "<Names as needed>"
         ]
      },
      "TRS":[
         "<Township/Range/Section reference 1, e.g., T2N R3W S14>",
         "<Township/Range/Section reference 2>"
      ],
      "<other relevant fields>":"<values>"
   }
}

Instructions:
1. Extract ALL text exactly as it appears in the document for "full_text"
2. Identify and extract complete legal descriptions, including all survey details
3. Use None or empty String for any fields not present in the document
4. Maintain original spelling and capitalization for names
5. If multiple properties are described, include all in the respective arrays
6. Add any document-specific fields not covered above as "<other relevant fields>"

Party Type Guidelines:
- For DEEDS: Use "grantor" and "grantee"
- For LEASES: Use "lessor" and "lessee"
- For DECREES:  Use "plaintiff" and "defendant"
- For STIPULATION: Use "Stipulating_Party_1", "Stipulating_Party_2" so on
- For OTHER DOCUMENTS: Use the party designations as they appear in the document"""),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            
            response = self._retry_operation(self._safe_generate_content, contents, generate_content_config)
            
            # Log token usage
            token_usage = {}
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = response.usage_metadata.prompt_token_count
                output_tokens = response.usage_metadata.candidates_token_count
                total_tokens = response.usage_metadata.total_token_count
                token_usage = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                logger.info(f"Token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            # Parse JSON response
            result = self._parse_json_response(response.text)
            result["token_usage"] = token_usage
            logger.info("Successfully extracted data from image bytes using Gemini AI")
            return result
            
        except GeminiOCRError:
            raise  # Re-raise our custom errors
        except Exception as e:
            error_info = self._handle_api_error(e, "process_image_bytes")
            logger.error(f"Unexpected error in process_image_bytes: {str(e)}")
            raise GeminiOCRError(f"Failed to process image bytes: {str(e)}", error_info["error_type"], e)

    def process_image_bytes_simplified(self, image_bytes: bytes, mime_type: str = "image/png", high_accuracy: bool = False) -> Dict[str, Any]:
        """
        Process image bytes with simplified prompt for multi-page documents.
        
        Args:
            image_bytes: Raw image bytes
            mime_type: MIME type of the image
            high_accuracy: Enable high-accuracy mode (removes thinking budget limitation)
            
        Returns:
            Dictionary containing extracted text and specific fields
        """
        fallback_structure = {
            "full_text": "",
            "legal_description_block": [],
            "reserve_retain": [],
            "oil_mineral": [],
            "TRS": []
        }
        
        try:
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(
                            mime_type=mime_type,
                            data=image_bytes,
                        ),
                        types.Part.from_text(text="""Carefully Extract and structure information from legal property document PDF images.

Task: Analyze carefully the provided legal property document image and extract all relevant information into the specified JSON format.

Output Format:
{
   "full_text":"<Complete verbatim extracted text from the document image>",
   "legal_description_block":[
      "<sentence that include legal property descriptions including metes and bounds,TRS or lot/block references,etc>"
   ],
   "judgment_description":["<sentence that include the decision reached by court as phrased in the document. So it should start with "IT IS ORDERED, ADJUDGED AND DECREED that..." or something similar>"],
   "reserve_retain":["<sentence contains any of the terms similar or equal to reservation,exception,or retain.>"],
   "oil_mineral":["sentence where either "oil" or "minerals" are mentioned"],
   "aliquot":["<Aliquot if any, description found in most documents,such as metes and bounds, lot/block references all.">"],
   "subject_to":["<sentence that include the phrase "subject to" focusing on documented encumbrances.>"],
   "Interest_fraction":"[<sentence that include number or percentage of interest transferred from the grantor to the grantee(s)> e.g "Grantsor, his heirs and assigns, an undivided 1/8th interest"]",
   "grantors_interest_mentioned":"<sentence provide an excerpt where there is a declaration of the grantor conveying "all" of their interest, which might refer broadly to conveying all the real property or all the parcel of land described>",
   "TRS":[
         "<Township/Range/Section reference 1, e.g.Township 7 North, Range 58 West , T2N R3W S14>",
         "<Township/Range/Section reference 2>"
      ]
}

Instructions:
1. Extract ALL text exactly as it appears in the document for "full_text"
2. Use empty String or None for any fields not present in the document, 

IMPORTANT: 
The fields reserve_retain, Interest_fraction, and subject_to must contain UNIQUE content only. Each sentence should appear in only ONE of these three fields. 
If a sentence could qualify for multiple fields, prioritize placement as follows:
First priority: reserve_retain (for reservation/exception/retain language)
Second priority: Interest_fraction (for interest transfer percentages/numbers e.g "Grantsor, his heirs and assigns, an undivided 1/8th interest")
Third priority: subject_to (for sentence that include the phrase "subject to")
"""),
                    ],
                ),
            ]
            
            # Determine if we should use high accuracy mode
            # For gemini-2.5-flash: use high_accuracy parameter
            # For all other models: always use high accuracy mode
            use_high_accuracy = high_accuracy if self.model == "gemini-2.5-flash" else True
            
            if use_high_accuracy:
                # High-accuracy mode: no thinking budget limitation
                generate_content_config = types.GenerateContentConfig(
                    response_mime_type="application/json",
                )
            else:
                # Default mode: fast processing with thinking budget limitation (only for flash model)
                generate_content_config = types.GenerateContentConfig(
                    thinking_config = types.ThinkingConfig(
                        thinking_budget=0,
                    ),
                    response_mime_type="application/json",
                )
            
            response = self._retry_operation(self._safe_generate_content, contents, generate_content_config)
            
            # Log and capture token usage
            token_usage = {}
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = response.usage_metadata.prompt_token_count
                output_tokens = response.usage_metadata.candidates_token_count
                total_tokens = response.usage_metadata.total_token_count
                token_usage = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                logger.info(f"Token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            try:
                result = self._parse_json_response(response.text)
                result["token_usage"] = token_usage
                logger.info("Successfully processed Image with simplified prompt using Gemini AI")
                return result
            except json.JSONDecodeError as json_error:
                logger.error(f"JSON parsing error: {json_error}")
                logger.error(f"try to repair the json")
                try:
                    result = json_repair.loads(response.text)
                    logger.info("Successfully parsed JSON after cleaning")
                    return result
                except Exception as e:
                    logger.error("Failed to parse JSON even after cleaning")
                    # Return a fallback structure
                    return {
                        "error": "JSON parsing failed",
                        "raw_response": response.text,
                        "full_text": "",
                        "legal_description_block": [],
                        "details": {}
                    } 
            
        
        except Exception as e:
            try:
                result = json_repair.loads(response.text)
                logger.info("Successfully parsed JSON after cleaning")
                return result
            except Exception as f:
                logger.error(f"Failed to parse JSON even after cleaning {str(f)}")
            error_info = self._handle_api_error(e, "process_image_bytes_simplified")
            logger.error(f"Unexpected error in process_image_bytes_simplified: {str(e)}")
            
            # Return fallback structure with error info
            fallback_structure.update({
                "error": str(e),
                "error_type": error_info["error_type"],
                "retry_recommended": error_info["retry_recommended"]
            })
            return fallback_structure

    def process_entire_pdf(self, pdf_path: str) -> Dict[str, Any]:
        """
        Process entire PDF file directly with Gemini AI for multi-page documents.
        
        Args:
            pdf_path: Path to the original PDF file
            
        Returns:
            Dictionary containing structured legal document information
        """
        try:
            # Read and encode PDF to base64
            with open(pdf_path, 'rb') as f:
                pdf_bytes = f.read()
            
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(
                            mime_type="application/pdf",
                            data=pdf_bytes,
                        ),
                        types.Part.from_text(text="""Carefully read, analyze, extract, and structure information from provided legal property document PDF image.

Task: Analyze the provided legal property document image and extract all relevant information into the specified JSON format.

Output Format:
{
   "details":{
      "document_type":"<Primary document category can be interpreted from the title of the document or first page of the document (Deed, Decree, Stipulation or Oil & Gas Lease)>",
      "document_subtype":"<Specific document type (e.g., Warranty Deed, Quitclaim Deed, Mineral Deed, Decree of Heirship, Quiet Title Decree,Stipulation of Interest)>",
      "document_date":"<Date in which the document was made and/or executed, use Format: YYYY-MM-DD>",
      "recorded_date":"<Date in which the document was recorded, use Format: YYYY-MM-DD>",
      "effective_date":"<Date in which the document became effective if any, use Format: YYYY-MM-DD>",
      "granting_language":"[<any sentences that include the land being conveyed by the grantor(or lessor ,plaintiff ,deceased ,stipulating party) for example:""(Grantor) does hereby grant, bargain, sell, convey, transfer, assign, and deliver unto (Grantee) (...) all of (Grantor’s) right, title and interest.>]"
      "reception_number":"<the reception or recording number of the document if any, should be number only>",
      "grantor":[{
          "name":"<Name of the grantor INCLUDING aliases,person's estate,trust name,trustee name,etc if any>",
          "address":"<Address of the grantor if any, change the state name to its abbreviation if any>", 
          "type":"<Type of the grantor, e.g.grantor, Lessor ,plaintiff ,Deceased,Stipulating_Party>"
      },// if there are multiple grantees, include all in the array],
      "grantee":[{
          "name":"<Name of the grantee INCLUDING aliases,person's estate,trust name,trustee name,etc if any>",
          "address":"<Address of the grantee if any, change the state name to its abbreviation if any>",
          "type":"<Type of the grantee, e.g.grantee, lessee, defendant,Recipients,Stipulating_Party>"
      },// if there are multiple grantees, include all in the array],
      "deed_details":{
         "grantors_interest":"<Specifically check if there is a declaration of the grantor conveying all or a portion of their interest return true or false otherwise return null>",
         "Interest_fraction":"<sentence that include if the extent of interest transferred from the grantor to the grantee(s)>",
         "subject_to":"<sentence that includes the phrase "subject to," focusing on documented encumbrances or reservations.>",
      },
      "lease_details":{
         "gross_acreage":"<number of the total acreage of the property>",
         "lease_royalty":"<number of the royalty percentage of the property>",
         "lease_primary_term":"<the year term of the lease>",
         "lease_secondary_lease_term":"<the secondary lease year term of the lease following the primary lease term if any>",
      },
      "county":"<primary county for the property being conveyed in this legal document if any> e.g Weld ",
      "state":"<primary state for the property being conveyed in this legal document if any> e.g Colorado",
      "secondary_state":"<any other state mentioned in the document if any> e.g Wyoming",
      "book_county":"<identifier book number for the document in the county record usually found near the reception number in the recording stamp or in a different recording stamp only containing the book and page>",
      "page_county":"<identifier pate number for the document in the county record usually found near the reception number in the recording stamp or in a different recording stamp only containing the book and page>",
      "<other relevant fields>":"<values>"
   }
}

Instructions:
1. Use None or empty String for any fields not present in the document
2. Maintain original spelling and capitalization for names
3. If multiple properties are described, include all in the respective arrays
4. for grantor and grantee address, it is important to change the state name to its abbreviation if found in the address
5. Add any document-specific fields not covered above as "<other relevant fields>"

Grantor and Grantee Guidelines:
1. Grantor is the party conveying/vesting/transfering/assigning rights or interests in the property. A single grantor name could includes the name of a trust along with the trustee(s) of the trust, or a person (or a deceased person's estate) with their legal representatives such as powers of attorney, executors, administrators, or conservators.
2. Grantee is party or entity being vested/granted rights or interests through the effect of the document. 

Example Grantor and Grantee:
- For DEEDS: "grantor" and "grantee"
- For LEASES(Oil and Gas Lease): "lessor" and "lessee"
- For DECREES(Quiet Title Decree,Order,Decree of Heirship etc):  "plaintiff" and "defendant"
- For STIPULATION: "stipulating party"
- For OTHER DOCUMENTS: the party designations as they appear in the document


IMPORTANT: If no values are found in the document for deed_details or lease_details, set the entire object to None.
Only populate these objects if the document contains the relevant information"""),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            
            response = self._retry_operation(self._safe_generate_content, contents, generate_content_config)
            
            # Log and capture token usage
            token_usage = {}
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = response.usage_metadata.prompt_token_count
                output_tokens = response.usage_metadata.candidates_token_count
                total_tokens = response.usage_metadata.total_token_count
                token_usage = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                logger.info(f"Token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            # Parse JSON response with improved error handling
            try:
                result = self._parse_json_response(response.text)
                result["token_usage"] = token_usage
                logger.info("Successfully processed entire PDF using Gemini AI")
                return result
            except json.JSONDecodeError as json_error:
                logger.error(f"JSON parsing error: {json_error}")
                logger.error(f"try to repair the json")
                try:
                    result = json_repair.loads(response.text)
                    logger.info("Successfully parsed JSON after cleaning")
                    return result
                except Exception as e:
                    logger.error("Failed to parse JSON even after cleaning")
                    # Return a fallback structure
                    return {
                        "error": "JSON parsing failed",
                        "raw_response": response.text,
                        "full_text": "",
                        "legal_description_block": [],
                        "details": {}
                    } 
        except Exception as e:
            logger.error(f"Error processing entire PDF with Gemini AI: {str(e)}")
            raise

    def process_pdf_from_result_folder(self, pdf_result_folder: str, original_pdf_path: str) -> Dict[str, Any]:
        """
        Process entire PDF file and save results.
        Processes all PDFs regardless of page count.
        
        Args:
            pdf_result_folder: Path to the PDF result folder
            original_pdf_path: Path to the original PDF file
            
        Returns:
            Dictionary containing structured legal document information
        """
        try:
            result_folder = Path(pdf_result_folder)
            
            # Check page count for logging purposes
            pages_folder = result_folder / "pages"
            if pages_folder.exists():
                page_files = list(pages_folder.glob("page_*.json"))
            else:
                page_files = []
            
            logger.info(f"PDF has {len(page_files)} page(s). Processing entire PDF: {original_pdf_path}")
            
            # Process the entire PDF with Gemini
            result = self.process_entire_pdf(original_pdf_path)
            
            # Save the result even if there were parsing errors
            output_file = result_folder / "full_pdf_analysis.json"
            try:
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(result, f, indent=2, ensure_ascii=False)
                logger.info(f"Full PDF analysis saved to {output_file}")
            except Exception as save_error:
                logger.error(f"Error saving PDF analysis: {save_error}")
                # Try to save raw response as backup
                backup_file = result_folder / "full_pdf_analysis_backup.txt"
                with open(backup_file, 'w', encoding='utf-8') as f:
                    f.write(str(result))
                logger.info(f"Backup analysis saved to {backup_file}")
            
            return result
            
        except Exception as e:
            logger.error(f"Error processing full PDF from result folder: {str(e)}")
            raise

    def process_extracted_text(self, ocr_text: str) -> Dict[str, Any]:
        """
        Process extracted OCR text to extract structured legal document information.
        
        Args:
            ocr_text: The extracted text from OCR processing
            
        Returns:
            Dictionary containing structured legal document information
        """
        try:
            prompt_text = f"""Extract and structure information from extracted legal property document ocr text.

Task: Analyze the provided extracted legal property document ocr text and extract all relevant information into the specified JSON format.

Output Format:
{{
   "legal_description_block":[
      "<sentence that include legal property descriptions including metes and bounds, lot/block references,etc>"
   ],
   "reserve_retain":["<sentence contains any of the terms similar or equal to reservation,exception,or retain.>"],
   "oil_mineral":["sentence where either "oil" or "minerals" are mentioned"],
   "details":{{
      "document_type":"<Primary document category (e.g., Deed, Decree, Stipulation, Lease)>",
      "document_subtype":"<Specific document type (e.g., Warranty Deed, Quitclaim Deed, Mineral Deed, Oil & Gas Lease, Decree of Heirship, Quiet Title Decree)>",
      "parties":{{
         "<party_type_1>":[
            "<Names of parties in this role>"
         ],
         "<party_type_2>":[
            "<Names of parties in this role>"
         ],
         "<additional_party_types>":[
            "<Names as needed>"
         ]
      }},
      "TRS":[
         "<Township/Range/Section reference 1, e.g., Township 7 North, Range 58 West , T2N R3W S14>",
         "<Township/Range/Section reference 2>"
      ],
      "deed_details":{{
         "grantors_interest":"<grantors interest in the property>",
         "Interest_fraction":"<sentence that include if the extent of interest transferred from the grantor to the grantee(s)>",
         "subject_to":"<sentence that includes the phrase "subject to," focusing on documented encumbrances or reservations.>",
      }},
      "lease_details":{{
         "gross_acreage":"<the total acreage of the property>",
         "lease_royalty":"<the royalty percentage of the property>",
         "lease_term":"<the term of the lease>",
      }},
      "<other relevant fields>":"<values>"
   }}
}}

Instructions:
1. Use None or empty String for any fields not present in the document
2. Identify and extract complete legal descriptions
3. Maintain original spelling and capitalization for names
4. If multiple properties are described, include all in the respective arrays
5. Add any document-specific fields not covered above as "<other relevant fields>"

Party Type Guidelines:
- For DEEDS: Use "grantor" and "grantee"
- For LEASES: Use "lessor" and "lessee"
- For DECREES:  Use "plaintiff" and "defendant"
- For STIPULATION: Use "Stipulating_Party_1", "Stipulating_Party_2" so on
- For OTHER DOCUMENTS: Use the party designations as they appear in the document

IMPORTANT: If no values are found in the document for deed_details or lease_details, set the entire object to None.
If the document is not a Deed,Decree, or Stipulation set "deed_details": None
If the document is not a lease, set "lease_details": None
Only populate these objects if the document contains the relevant information

ocr text: {ocr_text}"""
            
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(text=prompt_text),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            
            response = self._retry_operation(self._safe_generate_content, contents, generate_content_config)
            
            # Log and capture token usage
            token_usage = {}
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = response.usage_metadata.prompt_token_count
                output_tokens = response.usage_metadata.candidates_token_count
                total_tokens = response.usage_metadata.total_token_count
                token_usage = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                logger.info(f"Token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            # Parse JSON response with improved error handling
            try:
                result = self._parse_json_response(response.text)
                result["token_usage"] = token_usage
                logger.info("Successfully processed entire PDF using Gemini AI")
                return result
            except json.JSONDecodeError as json_error:
                logger.error(f"JSON parsing error: {json_error}")
                logger.error(f"try to repair the json")
                try:
                    result = json_repair.loads(response.text)
                    logger.info("Successfully parsed JSON after cleaning")
                    return result
                except Exception as e:
                    logger.error("Failed to parse JSON even after cleaning")
                    # Return a fallback structure
                    return {
                        "error": "JSON parsing failed",
                        "raw_response": response.text,
                        "full_text": "",
                        "legal_description_block": [],
                        "details": {}
                    } 
            
        except Exception as e:
            logger.error(f"Error processing extracted text with Gemini AI: {str(e)}")
            raise

    def extract_trs_details(self, pdf_path: str) -> Dict[str, Any]:
        """
        Extract TRS details from a PDF file using Gemini-2.5-Pro model.
        
        Args:
            pdf_path: Path to the PDF file
            
        Returns:
            Dictionary containing TRS_details array
        """
        try:
            # Read and encode PDF to base64
            with open(pdf_path, 'rb') as f:
                pdf_bytes = f.read()
            
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(
                            mime_type="application/pdf",
                            data=pdf_bytes,
                        ),
                        types.Part.from_text(text="""Carefully Extract and structure information from legal property document PDF images

Extract and  structure each Township , Range , Section  , aliquot and county found in the document

Output Format:
{
"TRS_details":[
        {
            "Township":"<Township number> e.g 10N",
            "Range":"<Range number> e.g 59W",
            "Section":"<Single Section number> e.g 10",
            "TRS":"<Township/Range/Section reference, e.g. T2N R3W S14>",
            "aliquot":"<Standardized aliquot term that refers to this TRS e.g. SE,SESE, NW,E2NW, Lot 1, All.>",
            "County":"<County name for related to the TRS, dont include the state name>",
        }, // if there are multiple TRS, include all in the array
    ]
}

Sample Output:
{
   "TRS_details":[
      {
         "Township":"4N",
         "Range":"63W",
         "Section":"12",
         "TRS":"T4N R63W S12",
         "aliquot":"W2NW,W2SE",
         "County":"Weld"
      },
      {
         "Township":"15S",
         "Range":"42E",
         "Section":"8",
         "TRS":"T15S R42E S8",
         "aliquot":"NENE",
         "County":"Weld"
      },
      {
         "Township":"2N",
         "Range":"68W",
         "Section":"36",
         "TRS":"T2N R68W S36",
         "aliquot":"All",
         "County":"Boulder"
      },
      {
         "Township":"7S",
         "Range":"95W",
         "Section":"25",
         "TRS":"T7S R95W S25",
         "aliquot":"Lot 1,Lot 2 (40.2),SW,SE,S2,NW,SWNE,NE",
         "County":"Eagle"
      }
   ]
}

Note:
Aliquot Standardization Rules
Apply these transformations to standardize aliquot descriptions:
1. Replace fractions with numbers:
- "½" → "2" (e.g., "S½" → "S2")
 -"¼" → remove entirely (e.g., "SW¼" → "SW")

2. Remove fraction notation:
- "1/4" → remove (e.g., "SW1/4NE1/4" → "SWNE")
- "1/2" → "2" (e.g., "E1/2NW1/4" → "E2NW")

3. Handle written descriptions:
- "½" → "2" (e.g., "S½" → "S2")
- "The East Half of the Northwest Quarter" → "E2NW" 

Important:
1. Use empty string for any fields not present in the document
2. If there is no TRS found in the documents , leave empty string
3. If multiple sections and multiple counties are referenced, create separate objects for each section and county"""),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            
            # Use gemini-2.5-pro model specifically for TRS extraction
            response = self._retry_operation(
                self._safe_generate_content_with_model,
                contents,
                generate_content_config,
                "gemini-2.5-pro"
            )
            
            # Log and capture token usage
            token_usage = {}
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = response.usage_metadata.prompt_token_count
                output_tokens = response.usage_metadata.candidates_token_count
                total_tokens = response.usage_metadata.total_token_count
                token_usage = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                logger.info(f"TRS extraction token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            # Parse JSON response with improved error handling
            try:
                result = self._parse_json_response(response.text)
                result["token_usage"] = token_usage
                logger.info("Successfully extracted TRS details using Gemini-2.5-Pro")
                return result
            except json.JSONDecodeError as json_error:
                logger.error(f"JSON parsing error in TRS extraction: {json_error}")
                logger.error(f"Attempting to repair JSON...")
                try:
                    result = json_repair.loads(response.text)
                    result["token_usage"] = token_usage
                    logger.info("Successfully parsed TRS JSON after repair")
                    return result
                except Exception as repair_error:
                    logger.error(f"TRS JSON repair failed: {repair_error}")
                    # Return fallback structure
                    return {
                        "error": "JSON parsing failed",
                        "raw_response": response.text,
                        "TRS_details": [],
                        "token_usage": token_usage
                    }
            
        except GeminiOCRError:
            raise  # Re-raise our custom errors
        except Exception as e:
            error_info = self._handle_api_error(e, "extract_trs_details")
            logger.error(f"Unexpected error in extract_trs_details: {str(e)}")
            raise GeminiOCRError(f"Failed to extract TRS details: {str(e)}", error_info["error_type"], e)

    def analyze_mineral_conveyance(self, pdf_path: str, target_property: Dict[str, Any], search_result: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Analyze a PDF to determine if it conveys mineral interest for a specific property.
        
        Args:
            pdf_path: Path to the PDF file
            target_property: Dictionary with Township, Range, Section, aliquot info
            
        Returns:
            Dictionary with detailed conveyance analysis
        """
        try:
            # Read and encode PDF to base64
            with open(pdf_path, 'rb') as f:
                pdf_bytes = f.read()
            
            target_township = target_property.get('Township', 'N/A')
            target_range = target_property.get('Range', 'N/A')
            target_section = target_property.get('Section', 'N/A')
            target_aliquot = target_property.get('aliquot', 'N/A')
            target_owners_mi = target_property.get('Owners_MI', 'N/A')
            target_county = target_property.get('County', 'N/A')
            
            expected_grantees_text = ""
            if search_result and 'grantees' in search_result:
                expected_grantees = search_result['grantees']
                expected_grantees_text = str(expected_grantees)
            else:
                expected_grantees_text = "No expected grantees found in search results"
            
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(
                            mime_type="application/pdf",
                            data=pdf_bytes,
                        ),
                        types.Part.from_text(text=f"""Analyze this legal property document to determine if it conveys any interest for the specific target property described below.

TARGET PROPERTY TO MATCH:
- Township: {target_township}
- Range: {target_range}
- Section: {target_section}
- Aliquot: {target_aliquot}

INITIAL GRANTOR OWNER MI PERCENTAGE :
{target_owners_mi}


EXPECTED GRANTEES:
{expected_grantees_text}

ANALYSIS INSTRUCTIONS:
1. First, identify ALL properties described in this document
2. Check if ANY of the properties match or overlap with the target property
3. Determine if this document conveys, transfers, or assigns Interest
4. Extract grantor and grantee information
5. if found grantee name from document is similar to one of list EXPECTED GRANTEES(like first, middle, last name), use the same name format(upper case,position of first, middle, last name) from expected grantees, for example : if one of expected grantees is "ADAM C HONE" and found in document as "Hone Adam C" then use "ADAM C HONE" as grantee name
6. Identify what fraction/percentage of mineral  or any property interest that match with target is being conveyed
7. Note any reservations by the grantor

Output Format:
{{
   "property_match": true/false,
   "property_descriptions": ["<all legal descriptions found in document>"],
   "target_property_found": {{
      "township_match": true/false,
      "range_match": true/false,
      "section_match": true/false,
      "aliquot_overlap": true/false,
      "matching_description": "<the specific legal description that matches target property>"
   }},
   "conveys_interest": true/false,
   "interest_type": "<type: oil and gas, minerals, oil/gas/minerals,surface etc.>",
   "document_type": "<document type: deed, lease, assignment, etc.>",
   "document_date": "<document date in YYYY-MM-DD format if found>",
   "effective_date": "<effective date in YYYY-MM-DD format if found>",
   "recording_date": "<recording date in YYYY-MM-DD format if found>",
   "grantor": {{
      "name": "<grantor name>",
      "interest_conveyed": "<percentage(if fraction, convert to percentage) being conveyed,number only>",
      "interest_reserved": "<percentage(if fraction, convert to percentage) reserved by grantor, if any, number only>",
   }},
   "grantees": [
      {{
         "name": "<grantee name ,if found name are similar to one of expected grantees, use that name format from expected grantees>",
         "interest_received": "<percentage(if fraction, convert to percentage) received,number only>"
      }}
   ],
   "conveyance_analysis": {{
      "total_interest_conveyed": "<total percentage(if fraction, convert to percentage) conveyed>",
      "final_grantor_owner_percentage":"<grantor own mi percentage left from initial after conveyed,number only>",
      "consideration": "<monetary consideration if mentioned>",
      "special_conditions": "<any special conditions, reservations, or limitations>",
      "conveyance_language": "<key phrases showing conveyance of mineral interest>"
   }},
   "analysis_confidence": "<high/medium/low>",
   "analysis_notes": "<detailed explanation of why this does/doesn't match and convey interest>"
}}

CRITICAL MATCHING RULES:
- INITIAL GRANTOR OWNER MI PERCENTAGE is assumption , change it if document specifically mention how much interest grantor own
- if found grantee name from document is similar to one of expected grantees, use the same name format from expected grantees, for example if one of expected grantees is "Adam C Hone" and found in document as "Hone Adam C" then use "Adam C Hone" as grantee name
- property_match = true ONLY if Township, Range, Section all match and aliquot overlaps or if there a statement in document that convey interest "all of the property" something like "ALL MINERAL INTERESTS IN X COUNTY CONVEYED:" even if it is not mentioned in the document
- If grantor "reserves" or "excepts" mineral/interest rights, then conveys_interest = false
- conveys_interest = true ONLY if document specifically mentions transferring mineral rights, oil and gas rights, mineral interests , surface or any
- if grantees join as tenant, put it as same object , and join there name in field name ,there interest_received should total all of them
- Be very precise about fractions - look for "1/2", "undivided 1/8", "50%", etc.
"""),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            
            response = self._retry_operation(self._safe_generate_content_with_model, contents, generate_content_config,"gemini-2.5-pro")
            logger.info(f"expected grantees: {expected_grantees_text}")
            # Log token usage
            token_usage = {}
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = response.usage_metadata.prompt_token_count
                output_tokens = response.usage_metadata.candidates_token_count
                total_tokens = response.usage_metadata.total_token_count
                token_usage = {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens
                }
                logger.info(f"Mineral conveyance analysis token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            # Parse JSON response
            try:
                result = self._parse_json_response(response.text)
                result["token_usage"] = token_usage
                logger.info("Successfully analyzed mineral conveyance using Gemini AI")
                return result
            except json.JSONDecodeError as json_error:
                logger.error(f"JSON parsing error in mineral conveyance analysis: {json_error}")
                logger.error(f"Attempting to repair JSON...")
                try:
                    result = json_repair.loads(response.text)
                    result["token_usage"] = token_usage
                    logger.info("Successfully parsed mineral conveyance JSON after repair")
                    return result
                except Exception as repair_error:
                    logger.error(f"Mineral conveyance JSON repair failed: {repair_error}")
                    # Return fallback structure
                    return {
                        "error": "JSON parsing failed",
                        "raw_response": response.text,
                        "property_match": False,
                        "conveys_mineral_interest": False,
                        "token_usage": token_usage
                    }
            
        except GeminiOCRError:
            raise  # Re-raise our custom errors
        except Exception as e:
            error_info = self._handle_api_error(e, "analyze_mineral_conveyance")
            logger.error(f"Unexpected error in analyze_mineral_conveyance: {str(e)}")
            raise GeminiOCRError(f"Failed to analyze mineral conveyance: {str(e)}", error_info["error_type"], e)

    def _safe_generate_content_with_model(self, contents, config, model_name):
        """
        Safely generate content with a specific model and proper error handling.
        
        Args:
            contents: Content to send to Gemini
            config: Generation configuration
            model_name: Specific model to use for this request
            
        Returns:
            Generated response
        """
        try:
            response = self.client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
            return response
        except Exception as e:
            error_info = self._handle_api_error(e, "generate_content_with_model")
            logger.error(f"Gemini API error with model {model_name}: {error_info}")
            raise GeminiOCRError(f"Gemini API call failed with model {model_name}: {str(e)}", error_info["error_type"], e)


def create_gemini_ocr_engine(api_key: Optional[str] = None, model: str = "gemini-2.5-flash", max_retries: int = 3, retry_delay: float = 2.0) -> GeminiOCREngine:
    """
    Factory function to create Gemini OCR Engine.
    
    Args:
        api_key: Google AI API key (if None, will try to get from environment)
        model: Gemini model to use (default: gemini-2.5-flash)
        max_retries: Maximum number of retries for failed operations
        retry_delay: Delay between retries in seconds
        
    Returns:
        Configured GeminiOCREngine instance
    """
    import os
    
    if api_key is None:
        api_key = os.getenv("GOOGLE_AI_API_KEY")
        
    if not api_key:
        raise ValueError("Google AI API key is required. Set GOOGLE_AI_API_KEY environment variable or pass api_key parameter.")
        
    return GeminiOCREngine(api_key=api_key, model=model, max_retries=max_retries, retry_delay=retry_delay) 