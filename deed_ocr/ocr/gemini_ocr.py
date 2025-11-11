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
    
    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", max_retries: int = 3, retry_delay: float = 2.0, prompt_save_dir: str = None):
        """
        Initialize Gemini OCR Engine.
        
        Args:
            api_key: Google AI API key
            model: Gemini model to use
            max_retries: Maximum number of retries for failed operations
            retry_delay: Delay between retries in seconds
            prompt_save_dir: Directory to save prompts and responses (optional)
        """
        self.api_key = api_key
        self.model = model
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.prompt_save_dir = prompt_save_dir
        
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
                    delay = self.retry_delay * (3 ** attempt)  # Exponential backoff
                    logger.warning(f"Gemini API attempt {attempt + 1} failed: {error_info['error_message']}. "
                                 f"Retrying in {delay} seconds...")
                    time.sleep(delay)
                else:
                    break
        
        raise last_error
    
    def _save_prompt_and_response(self, contents, response, operation_name: str, document_id: str = None):
        """
        Save prompt and response to text files if prompt_save_dir is set.
        
        Args:
            contents: Content sent to Gemini
            response: Response from Gemini
            operation_name: Name of the operation (e.g., 'analyze_mineral_conveyance')
            document_id: Optional document identifier for unique filenames
        """
        if not self.prompt_save_dir:
            return
        
        try:
            import os
            from datetime import datetime
            
            # Create prompts directory if it doesn't exist
            prompts_dir = os.path.join(self.prompt_save_dir, "gemini_prompts")
            os.makedirs(prompts_dir, exist_ok=True)
            
            # Generate unique filename
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            doc_suffix = f"_{document_id}" if document_id else ""
            base_filename = f"{operation_name}{doc_suffix}_{timestamp}"
            
            # Save prompt
            prompt_file = os.path.join(prompts_dir, f"{base_filename}_prompt.txt")
            with open(prompt_file, 'w', encoding='utf-8') as f:
                f.write(f"=== GEMINI API PROMPT ===\n")
                f.write(f"Operation: {operation_name}\n")
                f.write(f"Timestamp: {datetime.now().isoformat()}\n")
                f.write(f"Model: {self.model}\n")
                if document_id:
                    f.write(f"Document ID: {document_id}\n")
                f.write(f"\n=== CONTENT ===\n")
                
                for i, content in enumerate(contents):
                    f.write(f"\n--- Content {i+1} ---\n")
                    f.write(f"Role: {content.role}\n")
                    for j, part in enumerate(content.parts):
                        f.write(f"\nPart {j+1}:\n")
                        if hasattr(part, 'text') and part.text:
                            f.write(part.text)
                        elif hasattr(part, 'data'):
                            f.write(f"[Binary data - {len(part.data)} bytes]")
                        else:
                            f.write(f"[Part type: {type(part)}]")
            
            # Save response
            response_file = os.path.join(prompts_dir, f"{base_filename}_response.txt")
            with open(response_file, 'w', encoding='utf-8') as f:
                f.write(f"=== GEMINI API RESPONSE ===\n")
                f.write(f"Operation: {operation_name}\n")
                f.write(f"Timestamp: {datetime.now().isoformat()}\n")
                f.write(f"Model: {self.model}\n")
                if document_id:
                    f.write(f"Document ID: {document_id}\n")
                f.write(f"\n=== RESPONSE TEXT ===\n")
                if hasattr(response, 'text'):
                    f.write(response.text)
                else:
                    f.write(str(response))
                
                # Save token usage if available
                if hasattr(response, 'usage_metadata') and response.usage_metadata:
                    f.write(f"\n\n=== TOKEN USAGE ===\n")
                    f.write(f"Input tokens: {response.usage_metadata.prompt_token_count}\n")
                    f.write(f"Output tokens: {response.usage_metadata.candidates_token_count}\n")
                    f.write(f"Total tokens: {response.usage_metadata.total_token_count}\n")
            
            logger.info(f"Saved Gemini prompt and response: {base_filename}")
            
        except Exception as e:
            logger.warning(f"Failed to save prompt and response for {operation_name}: {e}")
    
    def _safe_generate_content(self, contents, config, operation_name: str = "unknown", document_id: str = None):
        """
        Safely generate content with proper error handling.
        
        Args:
            contents: Content to send to Gemini
            config: Generation configuration
            operation_name: Name of the operation for logging
            document_id: Optional document identifier
            
        Returns:
            Generated response
        """
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
            
            # Save prompt and response if directory is set
            self._save_prompt_and_response(contents, response, operation_name, document_id)
            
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

ASSUMED GRANTOR OWNER MI PERCENTAGE :
{target_owners_mi}


EXPECTED GRANTEES:
{expected_grantees_text}

ANALYSIS INSTRUCTIONS:
1. First, identify ALL properties described in this document
2. Check if ANY of the properties match or overlap with the target property
3. Determine if document conveys ownership, transfers, or assigns Interest
4. Determine grantor's ownership percentage: 
   - If document explicitly states grantor's total ownership, use that value
   - Otherwise, use ASSUMED GRANTOR OWNER MI PERCENTAGE as grantor's current ownership
   - Calculate remaining ownership as: current_ownership - interest_conveyed (EXCEPT for self-conveyances where ownership stays the same)
5. Extract grantor and grantee information
6. Identify very carefully what fraction/percentage of mineral or any property interest that match with target is being conveyed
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
         "name": "<grantee name ,if found grantee name from document is similar to one of list EXPECTED GRANTEES(like first, middle, last name), use the same name format(upper case,position of first, middle, last name) from expected grantees, for example : if one of expected grantees is "ADAM C HONE" and found in document as "Hone Adam C" then use "ADAM C HONE" as grantee names>",
         "interest_received": "<percentage(if fraction, convert to percentage) received,number only>",
         "join_as_tenants": "<true/false, if grantee joins as tenants in common/joint tenants>"
      }}
   ],
   "conveyance_analysis": {{
      "total_interest_conveyed": "<total percentage(if fraction, convert to percentage) conveyed>",
      "final_grantor_owner_percentage":"<CALCULATION: ASSUMED_GRANTOR_OWNER_MI_PERCENTAGE minus interest_conveyed. Example: if grantor had 87.5% and conveys 12.5%, result is 75.0. Number only, no negative values>",
      "consideration": "<monetary consideration if mentioned>",
      "special_conditions": "<any special conditions, reservations, or limitations>",
      "conveyance_language": "<key phrases showing conveyance of mineral interest>"
   }},
   "analysis_confidence": "<high/medium/low>",
   "analysis_notes": "<detailed explanation of why this does/doesn't match , convey interest, and any other important information>"
}}

CRITICAL RESERVATION HANDLING:
- If grantor reserves rights: conveys_interest = true ONLY if ANY interest is conveyed
- If interest_conveyed > 0, then conveys_interest = true
- Otherwise, conveys_interest = false

CRITICAL MATCHING RULES:
- property_match = true ONLY if:
  * Township, Range, Section all exactly match AND
  * (Aliquot descriptions have ANY overlap/intersection OR
   * Document describes broader area that encompasses target aliquots OR
   * Document explicitly states something like "ALL MINERAL INTERESTS IN X COUNTY CONVEYED")
  * IMPORTANT: If ANY portion of the target property aliquots are included in the document's legal description, consider it a match
  * Examples of valid matches:
    - Target: W2NW,W2W2E2NW,NWSW,W2NESW,W2SENESW
    - Document: W2NW,W2W2E2NW,NWSW,W2NESW,W2SESW (4/5 match = VALID MATCH)
    - Document: ALL OF SECTION 7 (encompasses target = VALID MATCH)
    - Document: SW (encompasses NWSW,W2NESW,W2SENESW = VALID MATCH)
  * Document explicitly states something like "ALL MINERAL INTERESTS IN X COUNTY CONVEYED" 
- For self-conveyances (grantor conveys to themselves, like changing title form): 
  * set final_grantor_owner_percentage = ASSUMED GRANTOR OWNER MI PERCENTAGE (ownership doesn't decrease)
  * set all grantee interest_received = "0"
- if found grantee name from document is similar to one of expected grantees, use the same name format from expected grantees, for example if one of expected grantees is "Adam C Hone" and found in document as "Hone Adam C" then use "Adam C Hone" as grantee name
- grantees join as tenants in common / joint tenants, must put it as same object , and join there name in field name ,there interest_received should total all of them
- Be very precise about fractions - look for "1/2", "undivided 1/8", "50%", etc.

CRITICAL CALCULATION RULES:
1. Determine grantor's current ownership:
   - If document explicitly states grantor's ownership percentage, use that
   - If document states grantor owns "all" or similar, use 100%
   - Otherwise, use ASSUMED_GRANTOR_OWNER_MI_PERCENTAGE

2. Identify conveyance type and calculate interest_conveyed:
   
   TYPE A - ABSOLUTE FRACTIONS (most common):
   - "conveys 1/8 interest" = 12.5% of total property
   - "conveys 1/4 mineral interest" = 25% of total property  
   - "conveys 50% interest" = 50% of total property
   - CALCULATION: interest_conveyed = fraction_value (as percentage)
   
   TYPE B - RELATIVE FRACTIONS (less common):
   - "conveys 1/2 of grantor's interest"
   - "conveys half of grantor's mineral rights"
   - "conveys all of grantor's interest"
   - CALCULATION: interest_conveyed = grantor_ownership × fraction_value
   
   TYPE C - ABSOLUTE AMOUNT WITH RESERVATION:
   - "conveys all interest, reserving 1/8"
   - CALCULATION: interest_conveyed = grantor_ownership - reserved_amount

3. Calculate final_grantor_owner_percentage:
   final_grantor_owner_percentage = grantor_ownership - interest_conveyed

4. Validation rules:
   - If final_grantor_owner_percentage < 0, set to 0
   - If interest_conveyed > grantor_ownership, flag as error but proceed
   - For self-conveyances: final_grantor_owner_percentage = grantor_ownership (unchanged)

CALCULATION EXAMPLES:

Example 1 - Absolute fraction:
Grantor has 100%, conveys "1/8 interest" 
→ interest_conveyed = 12.5% (absolute)
→ final_grantor_owner_percentage = 100% - 12.5% = 87.5%

Example 2 - Absolute fraction with partial ownership:
Grantor has 87.5%, conveys "1/8 interest"
→ interest_conveyed = 12.5% (absolute, not 87.5% × 1/8)
→ final_grantor_owner_percentage = 87.5% - 12.5% = 75.0%

Example 3 - Relative fraction:
Grantor has 87.5%, conveys "1/2 of grantor's interest"
→ interest_conveyed = 87.5% × 0.5 = 43.75%
→ final_grantor_owner_percentage = 87.5% - 43.75% = 43.75%

Example 4 - Conveyance with reservation:
Grantor has 100%, conveys "all interest, reserving 1/4"
→ interest_conveyed = 100% - 25% = 75%
→ final_grantor_owner_percentage = 100% - 75% = 25%

Example 5 - Error case:
Grantor has 50%, conveys "3/4 interest" (75%)
→ interest_conveyed = 75% (exceeds grantor's ownership!)
→ final_grantor_owner_percentage = 50% - 75% = 0% (set to 0, flag error)

Example 6 - Zero conveyance:
Grantor has 100%, "reserves all mineral interest" 
→ interest_conveyed = 0%
→ final_grantor_owner_percentage = 100% - 0% = 100%
→ conveys_interest = false

LANGUAGE DETECTION RULES:
- "1/8 interest", "25% interest", "one-fourth interest" = ABSOLUTE
- "1/2 of grantor's interest", "half of seller's rights" = RELATIVE  
- "all interest reserving X", "entire interest except X" = RESERVATION CALCULATION
- "all of grantor's interest", "grantor's entire interest" = RELATIVE (100% of grantor's amount)
"""),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            
            # Extract document ID from PDF path for logging
            import os
            document_id = os.path.splitext(os.path.basename(pdf_path))[0]
            
            response = self._retry_operation(self._safe_generate_content_with_model, contents, generate_content_config, "gemini-2.5-pro", "analyze_mineral_conveyance", document_id)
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
                        "conveys_interest": False,
                        "token_usage": token_usage
                    }
            
        except GeminiOCRError:
            raise  # Re-raise our custom errors
        except Exception as e:
            error_info = self._handle_api_error(e, "analyze_mineral_conveyance")
            logger.error(f"Unexpected error in analyze_mineral_conveyance: {str(e)}")
            raise GeminiOCRError(f"Failed to analyze mineral conveyance: {str(e)}", error_info["error_type"], e)

    def _safe_generate_content_with_model(self, contents, config, model_name, operation_name: str = "unknown", document_id: str = None):
        """
        Safely generate content with a specific model and proper error handling.
        
        Args:
            contents: Content to send to Gemini
            config: Generation configuration
            model_name: Specific model to use for this request
            operation_name: Name of the operation for logging
            document_id: Optional document identifier
            
        Returns:
            Generated response
        """
        try:
            response = self.client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
            
            # Save prompt and response if directory is set
            self._save_prompt_and_response(contents, response, f"{operation_name}_{model_name}", document_id)
            
            return response
        except Exception as e:
            error_info = self._handle_api_error(e, "generate_content_with_model")
            logger.error(f"Gemini API error with model {model_name}: {error_info}")
            raise GeminiOCRError(f"Gemini API call failed with model {model_name}: {str(e)}", error_info["error_type"], e)

    def deduce_final_ownership(self, valid_analyses: list, target_property: Dict[str, Any], initial_ownership: float = 100.0) -> Dict[str, Any]:
        """
        Deduce final ownership from chronologically sorted valid analysis JSON files.
        
        Args:
            valid_analyses: List of valid analysis dictionaries sorted chronologically
            target_property: Dictionary with target property information
            initial_ownership: Initial ownership percentage (default: 100.0%)
            
        Returns:
            Dictionary containing final ownership analysis and calculations
        """
        try:
            # Format the analysis data for the AI prompt
            analyses_text = ""
            for i, analysis in enumerate(valid_analyses, 1):
                recording_date_full = analysis.get('recording_date_full', None) or analysis.get('recording_date', '')
                analyses_text += f"\n=== TRANSACTION id {analysis.get('instrument_number', i)} ===\n"
                analyses_text += f"Recording Date: {recording_date_full}\n"
                analyses_text += f"Document Date: {analysis.get('document_date', 'N/A')}\n"
                analyses_text += f"Document Type: {analysis.get('document_type', 'N/A')}\n"
                analyses_text += f"Property Match: {analysis.get('property_match', False)}\n"
                analyses_text += f"Conveys Interest: {analysis.get('conveys_interest', False)}\n"
                
                grantor = analysis.get('grantor', {})
                analyses_text += f"\nGrantor: {grantor.get('name', 'N/A')}\n"
                analyses_text += f"Interest Conveyed: {grantor.get('interest_conveyed', '0')}%\n"
                analyses_text += f"Interest Reserved: {grantor.get('interest_reserved', '0')}%\n"
                
                grantees = analysis.get('grantees', [])
                analyses_text += f"\nGrantees:\n"
                for grantee in grantees:
                    analyses_text += f"  - {grantee.get('name', 'N/A')}: {grantee.get('interest_received', '0')}%\n"
                
                conveyance_analysis = analysis.get('conveyance_analysis', {})
                analyses_text += f"\nTotal Interest Conveyed: {conveyance_analysis.get('total_interest_conveyed', '0')}%\n"
                analyses_text += f"Final Grantor Owner Percentage: {conveyance_analysis.get('final_grantor_owner_percentage', '0')}%\n\n"
                analyses_text += f"Analysis Notes Transaction id {analysis.get('instrument_number', i)}: {analysis.get('analysis_notes', 'N/A')}\n\n"
                analyses_text += f"Special Conditions: {conveyance_analysis.get('special_conditions', 'None')}\n\n"
                analyses_text += f"Conveyance Language: {conveyance_analysis.get('conveyance_language', 'N/A')}\n"
            
            target_township = target_property.get('Township', 'N/A')
            target_range = target_property.get('Range', 'N/A')
            target_section = target_property.get('Section', 'N/A')
            target_aliquot = target_property.get('aliquot', 'N/A')
            
            contents = [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(text=f"""Analyze the complete chain of title for a mineral property and calculate the final ownership percentages.

TARGET PROPERTY:
- Township: {target_township}
- Range: {target_range}
- Section: {target_section}
- Aliquot: {target_aliquot}

INITIAL OWNERSHIP: {initial_ownership}% (assumed starting ownership)

CHRONOLOGICAL TRANSACTION CHAIN:
{analyses_text}

END OF CHRONOLOGICAL TRANSACTION CHAIN

ANALYSIS INSTRUCTIONS:
1. Process each transaction in chronological order (already sorted by recording date)
2. For each transaction that matches the target property:
   - Track how ownership changes from grantor to grantees
   - Account for any reservations by the grantor
   - Handle multiple grantees and their respective percentages
   - Consider special conditions  or limitations
3. Use the analysis notes in "Analysis Notes Transaction","Special Conditions", And "Conveyance Language" as second source to understand the transaction calculation and help analyze the ownership changes
4. Calculate the cumulative effect of all transactions
5. Determine the final ownership percentages for all current owners
6. Validate calculations (total should equal initial ownership unless there are errors)

CALCULATION RULES:
- For each valid conveyance:
  * Reduce grantor's ownership by interest_conveyed
  * Add interest_received to each grantee
  * Account for any interest_reserved by grantor
- Track ownership changes through the entire chain
- Handle complex scenarios like partial interests, joint ownership, etc.

IMPORTANT CONSIDERATIONS:
- Only process transactions where property_match = true
- Note that transactions came from AI analysis, so it might have some errors, so you need to check the "Analysis Notes Transaction", "Special Conditions", And "Conveyance Language" as supplementary source to understand the transaction and help analyze the ownership changes
- Pay attention to reservation language that might affect calculations
- Handle cases where the same person appears as both grantor and grantee in different transactions
- Account for fractional interests and ensure percentages are accurate
- Label the unknown owners as "Unknown Owner"
- Note any discrepancies or calculation errors

Output Format:
{{
   "final_ownership_analysis": {{
      "total_transactions_processed": <number>,
      "valid_conveyances_count": <number>,
      "initial_ownership_percentage": {initial_ownership}
   }},
   "ownership_changes": [
         {{
            "transaction_id": <transaction id>,
            "recording_date": "<Recording Date>",
            "grantor": "<name>",
            "grantees": ["<name1>", "<name2>"],
            "interest_conveyed": <percentage>,
            "interest_reserved": <percentage>,
            "ownership_before": {{"<owner>": <percentage>}},
            "ownership_after": {{"<owner>": <percentage>}}
         }}
      ]
   "final_ownership": [
      {{
         "name": "<owner_name>",
         "final_percentage": <final_percentage>,
         "transaction_id": <transaction id>
      }}
      //...if there are more owners, add them here
   ],
   "ownership_validation": {{
      "total_percentage": <sum_of_all_final_percentages>,
      "expected_total": {initial_ownership},
      "calculation_valid": true/false,
      "discrepancies": ["<any issues found>"]
   }},
   "summary": {{
      "primary_current_owners": ["<main owners with significant percentages>"],
      "total_owners_count": <number>,
      "largest_ownership_percentage": <percentage>,
      "smallest_ownership_percentage": <percentage>,
      "ownership_complexity": "simple/moderate/complex"
   }},
   "analysis_confidence": "high/medium/low",
   "analysis_notes": "<detailed explanation of the ownership calculation process and any special considerations, USE transaction id to reference the transaction>"
}}

CRITICAL NAME MATCHING REQUIREMENTS:
- Make sure all names in ownership_changes is consistent, for example if grantee or grantor name is "SCHNEIDER VICTOR A Estate" then the name in ownership_before or ownership_after should be also "SCHNEIDER VICTOR A Estate" 

CRITICAL CALCULATION REQUIREMENTS:
1. Process transactions in exact chronological order
2. Ensure mathematical accuracy in all percentage calculations
3. Account for all ownership transfers and reservations
4. Validate that total ownership percentages equal the initial amount
5. Handle edge cases like self-conveyances, partial interests, and complex ownership structures
6. Provide clear documentation of how final percentages were derived"""),
                    ],
                ),
            ]
            
            generate_content_config = types.GenerateContentConfig(
                response_mime_type="application/json",
            )
            with open("contents.txt", "w") as f:
                for i, content in enumerate(contents):
                        f.write(f"\n--- Content {i+1} ---\n")
                        f.write(f"Role: {content.role}\n")
                        for j, part in enumerate(content.parts):
                            f.write(f"\nPart {j+1}:\n")
                            if hasattr(part, 'text') and part.text:
                                f.write(part.text)
                            elif hasattr(part, 'data'):
                                f.write(f"[Binary data - {len(part.data)} bytes]")
                            else:
                                f.write(f"[Part type: {type(part)}]")
            
            response = self._retry_operation(self._safe_generate_content_with_model, contents, generate_content_config, "gemini-2.5-pro", "deduce_final_ownership_csv")
            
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
                logger.info(f"Final ownership analysis token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
            
            # Parse JSON response
            try:
                result = self._parse_json_response(response.text)
                result["token_usage"] = token_usage
                logger.info("Successfully deduced final ownership using Gemini AI")
                return result
            except json.JSONDecodeError as json_error:
                logger.error(f"JSON parsing error in final ownership analysis: {json_error}")
                logger.error(f"Attempting to repair JSON...")
                try:
                    result = json_repair.loads(response.text)
                    result["token_usage"] = token_usage
                    logger.info("Successfully parsed final ownership JSON after repair")
                    return result
                except Exception as repair_error:
                    logger.error(f"Final ownership JSON repair failed: {repair_error}")
                    # Return fallback structure
                    return {
                        "error": "JSON parsing failed",
                        "raw_response": response.text,
                        "final_ownership_percentages": {},
                        "analysis_confidence": "low",
                        "token_usage": token_usage
                    }
            
        except GeminiOCRError:
            raise  # Re-raise our custom errors
        except Exception as e:
            error_info = self._handle_api_error(e, "deduce_final_ownership")
            logger.error(f"Unexpected error in deduce_final_ownership: {str(e)}")
            raise GeminiOCRError(f"Failed to deduce final ownership: {str(e)}", error_info["error_type"], e)

    def deduce_final_ownership_csv(self, valid_analyses: list, target_property: Dict[str, Any], initial_ownership: float = 100.0) -> Dict[str, Any]:
            """
            Deduce final ownership from chronologically sorted valid analysis JSON files.
            
            Args:
                valid_analyses: List of valid analysis dictionaries sorted chronologically
                target_property: Dictionary with target property information
                initial_ownership: Initial ownership percentage (default: 100.0%)
                
            Returns:
                Dictionary containing final ownership analysis and calculations
            """
            try:
                # Format the analysis data for the AI prompt
                analyses_text = ""
                for i, analysis in enumerate(valid_analyses, 1):
                    recording_date_full = analysis.get('recording_date_full', None) or analysis.get('recording_date', '')
                    analyses_text += f"\n=== TRANSACTION id {analysis.get('instrument_number', i)} ===\n"
                    analyses_text += f"Recording Date: {recording_date_full}\n"
                    analyses_text += f"Document Date: {analysis.get('document_date', 'N/A')}\n"
                    analyses_text += f"Document Type: {analysis.get('document_type', 'N/A')}\n"
                    analyses_text += f"Property Match: {analysis.get('property_match', False)}\n"
                    analyses_text += f"Conveys Interest: {analysis.get('conveys_interest', False)}\n"
                    
                    grantor = analysis.get('grantor', {})
                    analyses_text += f"\nGrantor: {grantor.get('name', 'N/A')}\n"
                    analyses_text += f"Interest Conveyed: {grantor.get('interest_conveyed', '0')}%\n"
                    analyses_text += f"Interest Reserved: {grantor.get('interest_reserved', '0')}%\n"
                    
                    grantees = analysis.get('grantees', [])
                    analyses_text += f"\nGrantees:\n"
                    for grantee in grantees:
                        analyses_text += f"  - {grantee.get('name', 'N/A')}: {grantee.get('interest_received', '0')}%\n"
                    
                    conveyance_analysis = analysis.get('conveyance_analysis', {})
                    analyses_text += f"\nTotal Interest Conveyed: {conveyance_analysis.get('total_interest_conveyed', '0')}%\n"
                    analyses_text += f"Final Grantor Owner Percentage: {conveyance_analysis.get('final_grantor_owner_percentage', '0')}%\n\n"
                    analyses_text += f"Analysis Notes Transaction id {analysis.get('instrument_number', i)}: {analysis.get('analysis_notes', 'N/A')}\n\n"
                    analyses_text += f"Special Conditions: {conveyance_analysis.get('special_conditions', 'None')}\n\n"
                    analyses_text += f"Conveyance Language: {conveyance_analysis.get('conveyance_language', 'N/A')}\n"
                
                target_township = target_property.get('Township', 'N/A')
                target_range = target_property.get('Range', 'N/A')
                target_section = target_property.get('Section', 'N/A')
                target_aliquot = target_property.get('aliquot', 'N/A')
                
                contents = [
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(text=f"""Analyze the complete chain of title for a mineral property , Track the ownership changes and calculate the final ownership percentages.

    TARGET PROPERTY:
    - Township: {target_township}
    - Range: {target_range}
    - Section: {target_section}
    - Aliquot: {target_aliquot}

    INITIAL OWNERSHIP: {initial_ownership}% (assumed starting ownership)

    CHRONOLOGICAL TRANSACTION CHAIN:
    {analyses_text}

    END OF CHRONOLOGICAL TRANSACTION CHAIN

    ANALYSIS INSTRUCTIONS:
    1. Process each transaction in chronological order (already sorted by recording date)
    2. For each transaction that matches the target property:
        - Track how ownership changes from grantor to grantees
        - Account for any reservations by the grantor
        - Handle multiple grantees and their respective percentages
        - Consider special conditions  or limitations
    3. 3. Use the analysis notes in "Analysis Notes Transaction","Special Conditions", And "Conveyance Language" as second source to understand the transaction calculation and help analyze the ownership changes  
    4. Calculate the cumulative effect of all transactions
    5. Track the ownership changes in the Chain of Title
    6. Determine the final ownership percentages for all current owners
    7. Validate calculations (total should equal initial ownership unless there are errors)

    CALCULATION RULES:
    - For each valid conveyance:
        * Reduce grantor's ownership by interest_conveyed
        * Add interest_received to each grantee
        * Account for any interest_reserved by grantor
    - Track ownership changes through the entire chain
    - Handle complex scenarios like partial interests, joint ownership, etc.


    IMPORTANT CONSIDERATIONS:
    - Only process transactions where property_match = true
    - note that transactions came from AI analysis, so it might have some errors, so you need to check the "Analysis Notes Transaction" as supplementary source
    - Pay attention to reservation language that might affect calculations
    - Handle cases where : 
        * the same person appears as both grantor and grantee in different transactions
        * grantee or grantor is join as tenants in common / joint tenants
    - Account for fractional interests and ensure percentages are accurate
    - Label the unknown owners as "Unknown Owner"
    - Note any discrepancies or calculation errors

    Output Format:
    {{
        "chain_of_title": [
            // initial Chain of Title
            {{
                "grantor": "<Grantor>",
                "grantee": "<should be empty>",
                "Rec. No.": "<Transaction id>",
                "MI Grantor": "<percentage of ownership of the grantor(initial ownership)>",
                "recording_date": "<Recording Date of transaction>",
                "MI Grantee": "<should be empty>",
            }},
            // ownership changes in the Chain of Title
            {{
                "grantor": "<Grantor>",
                "grantee": "<Grantee1>",
                "Rec. No.": "<Transaction id>",
                "recording_date": "<Recording Date of transaction>",
                "MI Grantor": "<percentage of ownership of the grantor reserved>",
                "MI Grantee": "<percentage of ownership of the grantee received>",
            }},
            #...if there are more, add them here
        ]
        "final_ownership": [
            {{
                "name": "<owner_name>",
                "final_percentage": "<final_percentage>",
                "recording_date": "<Recording Date of transaction>",
                "Rec. No.": "<Transaction id>",
            }}
            #...if there are more owners, add them here
        ].
        "analysis_confidence": "high/medium/low",
        "analysis_notes": "<detailed explanation of the ownership tracking and calculation process>",
        "discrepancies": "<any issues found>"
    }}

    Example Output:
    {{
        "chain_of_title": [
            {{
                "grantor": "WILLIAM HEISER",
                "grantee": "",
                "Rec. No.": "1650511",
                "recording_date": "09/26/1974",
                "MI Grantor": "100",
                "MI Grantee": "",
            }},
            {{
                "grantor": "WILLIAM HEISER",
                "grantee": "BOYLE KATHY HEISER",
                "Rec. No.": "1650512",
                "recording_date": "09/26/1975",
                "MI Grantor": "87.50",
                "MI Grantee": "12.50",
            }},
            {{
                "grantor": "WILLIAM HEISER",
                "grantee": "HEISER MARC WILLIAM",
                "Rec. No.": "1650512",
                "recording_date": "09/26/1975",
                "MI Grantor": "0",
                "MI Grantee": "87.50",
            }}
            #...if there are more, add them here
        ]
        "final_ownership": [
            {{
                "name": "HEISER MARC WILLIAM",
                "final_percentage": "87.50",
                "Rec. No.": "1650512",
                "recording_date": "09/26/1975",
            }},
            {{
                "name": "BOYLE KATHY HEISER",
                "final_percentage": "12.50",
                "Rec. No.": "1650512",
                "recording_date": "09/26/1975",
            }},
        ],
        "analysis_confidence": "high",
        "analysis_notes": "the ownership changes are straightforward, and the ownership percentages are calculated correctly, with some note on transaction 1650512,,,,"
    }}

    CHAIN OF TITLE RULES:
    - if multpile grantees found in the same valid transaction, put separate object for each grantee UNLESS grantees join as tenants in common / joint tenants
    - Ensure MI Grantor and MI Grantee calculated correctly


    CRITICAL CALCULATION REQUIREMENTS:
    1. Process transactions in exact chronological order
    2. Ensure mathematical accuracy in all percentage calculations
    3. Account for all ownership transfers and reservations
    4. Validate that total ownership percentages equal the initial amount
    5. Handle edge cases like self-conveyances, partial interests, and complex ownership structures
    6. Provide clear documentation of how final percentages were derived"""),
                        ],
                    ),
                ]
                
                generate_content_config = types.GenerateContentConfig(
                    response_mime_type="application/json",
                )
                
                response = self._retry_operation(self._safe_generate_content_with_model, contents, generate_content_config, "gemini-2.5-pro", "deduce_final_ownership_csv")
                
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
                    logger.info(f"Final ownership analysis token usage - Input: {input_tokens}, Output: {output_tokens}, Total: {total_tokens}")
                
                # Parse JSON response
                try:
                    result = self._parse_json_response(response.text)
                    result["token_usage"] = token_usage
                    logger.info("Successfully deduced final ownership using Gemini AI")
                    return result
                except json.JSONDecodeError as json_error:
                    logger.error(f"JSON parsing error in final ownership analysis: {json_error}")
                    logger.error(f"Attempting to repair JSON...")
                    try:
                        result = json_repair.loads(response.text)
                        result["token_usage"] = token_usage
                        logger.info("Successfully parsed final ownership JSON after repair")
                        return result
                    except Exception as repair_error:
                        logger.error(f"Final ownership JSON repair failed: {repair_error}")
                        # Return fallback structure
                        return {
                            "error": "JSON parsing failed",
                            "raw_response": response.text,
                            "final_ownership_percentages": {},
                            "analysis_confidence": "low",
                            "token_usage": token_usage
                        }
                
            except GeminiOCRError:
                raise  # Re-raise our custom errors
            except Exception as e:
                error_info = self._handle_api_error(e, "deduce_final_ownership")
                logger.error(f"Unexpected error in deduce_final_ownership: {str(e)}")
                raise GeminiOCRError(f"Failed to deduce final ownership: {str(e)}", error_info["error_type"], e)

def create_gemini_ocr_engine(api_key: Optional[str] = None, model: str = "gemini-2.5-flash", max_retries: int = 5, retry_delay: float = 10.0, prompt_save_dir: str = None) -> GeminiOCREngine:
    """
    Factory function to create Gemini OCR Engine.
    
    Args:
        api_key: Google AI API key (if None, will try to get from environment)
        model: Gemini model to use (default: gemini-2.5-flash)
        max_retries: Maximum number of retries for failed operations
        retry_delay: Delay between retries in seconds
        prompt_save_dir: Directory to save prompts and responses (optional)
        
    Returns:
        Configured GeminiOCREngine instance
    """
    import os
    
    if api_key is None:
        api_key = os.getenv("GOOGLE_AI_API_KEY")
        
    if not api_key:
        raise ValueError("Google AI API key is required. Set GOOGLE_AI_API_KEY environment variable or pass api_key parameter.")
        
    return GeminiOCREngine(api_key=api_key, model=model, max_retries=max_retries, retry_delay=retry_delay, prompt_save_dir=prompt_save_dir) 