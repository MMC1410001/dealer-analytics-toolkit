from fastapi import File, UploadFile, Form, HTTPException, APIRouter, Header
from fastapi.responses import JSONResponse
from typing import Optional
import shutil
from pathlib import Path
import os
import tempfile
import re
from typing import Dict
import PyPDF2
from PIL import Image
import pytesseract
from pdf2image import convert_from_path
from datetime import datetime
import numpy as np
from rapidfuzz import fuzz
from io import BytesIO
import base64
import platform
import time
import gc
import logging
import json

# Only set Tesseract path on Windows
if platform.system() == 'Windows':
    pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

# ==================== LOGGING CONFIGURATION ====================
   
log_dir = "logs"
if not os.path.exists(log_dir):
    os.makedirs(log_dir)

failed_logger = logging.getLogger("gst_failed_requests")
failed_logger.setLevel(logging.ERROR)

failed_handler = logging.FileHandler(
    os.path.join(log_dir, "gst_logs.jsonl"),
    mode='a',
    encoding='utf-8'
)

failed_handler.setLevel(logging.ERROR)
failed_handler.setFormatter(logging.Formatter('%(message)s'))
failed_handler.stream.reconfigure(line_buffering=True) 
failed_logger.addHandler(failed_handler)
failed_logger.propagate = False  

# ==================== LOGGING HELPER FUNCTION ====================

def log_failed_request(
    error_detail: str,
    input_data: Dict,
    customer_id: Optional[str],
    error_type: str = "ERROR",
    exception: Optional[Exception] = None
):
    """Log failed request with all input details"""
    log_message = {
        "timestamp": datetime.now().strftime('%d-%m-%Y %H:%M:%S'),
        "customer_id": customer_id or "N/A",
        "error_type": error_type,
        "error_detail": error_detail,
        "input_data": {
            "legal_name": input_data.get("legal_name", "N/A"),
            "registration_number": input_data.get("registration_number", "N/A"),
            "document_provided": input_data.get("document_provided", False),
        },
        "exception": str(exception) if exception else None
    }
    
    failed_logger.error(json.dumps(log_message))

    for handler in failed_logger.handlers:
        handler.flush()
          
# gst_router.py
router = APIRouter(
    prefix="/gst_api",
    tags=["GST"]
)

# ==================== KEEP YOUR EXISTING CLASSES (WITHOUT DETECTION) ====================

class TextExtractor:
    """Extract text from PDF and images with hybrid approach"""
    
    @staticmethod
    def extract_first_page(file_path: str) -> str:
        """Extract text from first page for classification using HYBRID approach"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            try:
                text = ""
                with open(file_path, 'rb') as file:
                    pdf_reader = PyPDF2.PdfReader(file)
                    num_pages = min(len(pdf_reader.pages), 1)
                    
                    for page_num in range(num_pages):
                        page = pdf_reader.pages[page_num]
                        pypdf_text = page.extract_text()
                        
                        # HYBRID: Always OCR for classification
                        ocr_text = TextExtractor._ocr_pdf_page(file_path, page_num)
                        
                        # Combine both
                        page_text = pypdf_text + "\n" + ocr_text
                        text += page_text + "\n"
                        
                #print(f"text for doc detection:{text}")
                return text
            except Exception as e:
                raise Exception(f"PDF extraction failed: {str(e)}")
        
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            return TextExtractor.extract_from_image(file_path)
        
        return ""

    @staticmethod
    def _ocr_pdf_page(pdf_path: str, page_num: int) -> str:
        """OCR a specific PDF page with better configuration"""
        images = None
        try:
            # Convert PDF page to image with higher DPI for better OCR
            images = convert_from_path(
                pdf_path, 
                first_page=page_num+1, 
                last_page=page_num+1,
                dpi=300  # Higher DPI for better text recognition
            )
            if images:
                # Use custom OCR config for better results
                custom_config = r'--oem 3 --psm 6'
                text = pytesseract.image_to_string(images[0], config=custom_config)
                return text
        except Exception as e:
            raise Exception(f"PDF to Image conversion or Tesseract OCR failed: {str(e)}")
        finally:
            if images:
                for img in images:
                    img.close()
        return ""

    @staticmethod  
    def extract_from_image(file_path: str) -> str:
        """Extract text from image using multiple OCR configs"""
        image = None
        try:
            image = Image.open(file_path)
            
            # Try multiple configurations and combine results
            configs = [
                r'--oem 3 --psm 6',   # Uniform block of text
                r'--oem 3 --psm 3',   # Fully automatic page segmentation
                r'--oem 3 --psm 11',  # Sparse text
            ]
            
            all_text = []
            for config in configs:
                try:
                    text = pytesseract.image_to_string(image, config=config)
                    if text.strip():
                        all_text.append(text)
                except Exception as ocr_error:
                    raise Exception(f"Tesseract OCR failed with config {config}: {str(ocr_error)}")
            
            # Combine all extracted text
            combined_text = "\n".join(all_text)
            #print(f"ocr image text {combined_text}")
            return combined_text
            
        except Exception as e:
            raise Exception(f"Image extraction failed: {str(e)}")
        finally:
            if image is not None:
                image.close()


class RegexExtractor:
    """Extract structured data using regex patterns"""
    
    @staticmethod
    def clean_text(text: str) -> str:
        """Clean and normalize text"""
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    
    @staticmethod
    def extract_gst_data(text: str) -> Dict:
        """Extract data from GST certificate"""
        data = {
            "legal_name": None,
            "trade_name": None,
            "registration_number": None,
            "type_of_registration": None,
            "validity_from": None,
            "validity_to": None
        }
        
        text_upper = text.upper()
        
        # Extract Registration Number (GSTIN)
        # GSTIN Format: 2 digits + 5 letters + 4 digits + 1 letter + 1 digit + 1 letter + 1 alphanumeric
        gstin_patterns = [
            # PRIMARY: Registration Number (as shown in document)
            r'(?:REGISTRATION\s+NUMBER|REG\s*\.?\s*NUMBER)\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9])',
            # FALLBACK: GSTIN variations
            r'GSTIN\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9])',
            r'(?:GSTIN|GST\s+NO)\s*:?\s*(\d{2}[A-Z]{3,5}\d{4}[A-Z]?\d?[A-Z]?[A-Z0-9]?)',  # Partial
            # LAST RESORT: Any 15-char GSTIN pattern
            r'\b(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9])\b',
        ]
        
        for pattern in gstin_patterns:
            gstin_match = re.search(pattern, text_upper)
            if gstin_match:
                data["registration_number"] = gstin_match.group(1)
                break
        
        # Extract Type of Registration
        type_patterns = [
            r'TYPE\s+OF\s+REGISTRATION\s*:?\s*(REGULAR|COMPOSITION|CASUAL|NON-RESIDENT)',
            r'REGISTRATION\s+TYPE\s*:?\s*(REGULAR|COMPOSITION|CASUAL|NON-RESIDENT)',
            r'TYPE\s*:?\s*(REGULAR|COMPOSITION|CASUAL|NON-RESIDENT)',
        ]
        
        for pattern in type_patterns:
            type_match = re.search(pattern, text_upper)
            if type_match:
                data["type_of_registration"] = type_match.group(1).strip()
                break

        # More promising output
        # valid_types = {"REGULAR", "COMPOSITION", "CASUAL", "NON-RESIDENT"}

        # if data["type_of_registration"] not in valid_types:
        #     data["type_of_registration"] = "0"

        # Extract Legal Name
        legal_name_patterns = [
            r'(?:LEGAL\s+NAME|NAME\s+OF\s+BUSINESS)\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100}?)(?:\s+TRADE|\s+ADDRESS|\s+GSTIN|\n)',
            r'LEGAL\s+NAME\s+OF\s+BUSINESS\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100})',
            r'TAXPAYER\s+NAME\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100})',
        ]
        
        for pattern in legal_name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                name = re.sub(r'\s+', ' ', name)
                if len(name) > 3:
                    data["legal_name"] = name
                    break

        # Extract Trade Name
        trade_name_patterns = [
            # Look for trade name between the label and the next section header
            r'TRADE\s+NAME(?:,?\s*IF\s+ANY)?\s*:?\s*([^\n]{3,80}?)(?=\s*\n\s*(?:[A-Z\s]{5,}:|CONSTITUTION|ADDRESS|PRINCIPAL|GSTIN|REGISTRATION|NATURE|DATE|$))',
        ]
        
        for pattern in trade_name_patterns:
            trade_match = re.search(pattern, text_upper)
            if trade_match:
                trade_name = trade_match.group(1).strip()
                trade_name = re.sub(r'\s+', ' ', trade_name)
                
                # Generic validation logic
                # 1. Must have letters (not just numbers/symbols)
                # 2. Should not be common "not applicable" phrases
                # 3. Should not start with numbering (1., 2., 3., etc.)
                # 4. Should not be a section header (all caps words > 4 words usually = header)
                
                has_letters = bool(re.search(r'[A-Z]{2,}', trade_name))
                is_placeholder = trade_name in ['NA', 'NOT APPLICABLE', 'NIL', 'NONE', '-', 'N/A', 'NOT AVAILABLE']
                starts_with_number = bool(re.match(r'^\d+\.', trade_name))
                looks_like_header = len(trade_name.split()) > 4 and trade_name.replace(' ', '').replace('.', '').replace(',', '').isalpha()
                
                if (len(trade_name) > 2 and 
                    has_letters and 
                    not is_placeholder and 
                    not starts_with_number and
                    not looks_like_header):
                    data["trade_name"] = trade_name
                    break
        
        # Extract Validity Dates
        validity_patterns = [
            r'(?:VALID\s+FROM|VALIDITY\s+FROM|FROM)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'(?:CERTIFICATE\s+EFFECTIVE\s+FROM|EFFECTIVE\s+FROM)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
        ]
        
        for pattern in validity_patterns:
            from_match = re.search(pattern, text_upper)
            if from_match:
                data["validity_from"] = RegexExtractor.normalize_date(from_match.group(1))
                break
        
        validity_to_patterns = [
            r'(?:VALID\s+TO|VALIDITY\s+TO|TO|VALID\s+UPTO)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'(?:VALID\s+TO|TO)\s*:?\s*(NOT\s+APPLICABLE|NA)',
        ]
        
        for pattern in validity_to_patterns:
            to_match = re.search(pattern, text_upper)
            if to_match:
                to_date = to_match.group(1)
                if 'NOT' in to_date or 'NA' in to_date:
                    data["validity_to"] = "Not Applicable"
                else:
                    data["validity_to"] = RegexExtractor.normalize_date(to_date)
                break
        
        return data
    
    @staticmethod
    def normalize_date(date_str: str) -> str:
        """Normalize date to DD/MM/YYYY format"""
        try:
            formats = ['%d/%m/%Y', '%d-%m-%Y', '%d %m %Y', '%d%m%Y']
            
            for fmt in formats:
                try:
                    dt = datetime.strptime(date_str.replace('-', '/').replace(' ', '/'), fmt)
                    return dt.strftime('%d/%m/%Y')
                except:
                    continue
            
            return date_str
        except:
            return date_str


class NameMatcher:
    """Fuzzy matching for business names"""

    def __init__(self, threshold: int = 90):
        """
        Initialize matcher with threshold

        Args:
            threshold: Minimum score for a match (default 90)
        """
        self.threshold = threshold

    def normalize_name(self, name: str) -> str:
        """Normalize name for comparison"""
        if not name:
            return ""

        # Step 1: Convert to lowercase
        name = name.lower().strip()

        # Step 2: Remove M/S, M/s prefixes (with or without slash)
        name = re.sub(r'^m/?s\.?\s*', '', name)

        # Step 3: Remove special characters but keep spaces
        name = re.sub(r'[^\w\s]', ' ', name)

        # Step 4: Remove extra whitespace
        name = ' '.join(name.split())

        return name.strip()

    def calculate_similarity(self, name1: str, name2: str) -> float:
        """Calculate fuzzy matching score (weighted average)"""
        norm1 = self.normalize_name(name1)  # name1 = input_name (user provided)
        norm2 = self.normalize_name(name2)  # name2 = extracted_name (from document)

        # Calculate fuzzy scores
        simple_ratio = fuzz.ratio(norm1, norm2)
        token_sort_ratio = fuzz.token_sort_ratio(norm1, norm2)

        # # Debug
        # print(f" Simple Ratio: {simple_ratio}")
        # print(f" Token Sort Ratio: {token_sort_ratio}")

        # Weighted average
        weighted_average = (
            simple_ratio * 0.70 +
            token_sort_ratio * 0.30
        )

        return weighted_average
    
    def match(self, input_name: str, extracted_name: str) -> Dict:
        """Match input name with extracted name and return result"""
        if not input_name or not extracted_name or extracted_name == "0":
            return {
                "matched": False,
                "score": None
            }
        
        score = self.calculate_similarity(input_name, extracted_name)
        is_match = score >= self.threshold
        
        return {
            "matched": is_match,
            "score": round(score, 1)
        }


# ==================== HELPER FUNCTIONS ====================

def normalize_registration_number(reg_num: str) -> str:
    """Normalize registration number by removing spaces, dashes, and converting to uppercase"""
    if not reg_num:
        return ""
    # Remove spaces, dashes, and convert to uppercase
    return re.sub(r'[\s\-]', '', reg_num.upper())


def compare_registration_numbers(input_reg: str, extracted_reg: str) -> bool:
    """Compare two registration numbers with minor formatting tolerance"""
    # Normalize both
    norm_input = normalize_registration_number(input_reg)
    norm_extracted = normalize_registration_number(extracted_reg)
    
    # Simple comparison
    return norm_input == norm_extracted


# ==================== GST API ENDPOINT ROUTER ====================

@router.post("/process")           
async def process_gst_document(
    document_base64: Optional[str] = Form(None),  # For both images AND PDFs as base64
    document: Optional[UploadFile] = File(None),  # For both PDF and Image file uploads
    legal_name: str = Form(...),
    registration_number: str = Form(...),
    customer_id: Optional[str] = Header(None),
):
    """
    Process GST document and extract data with matching
    
    Args:
        document_base64: Base64 encoded file (PDF or Image: JPG, PNG, TIFF, BMP). 
                         Provide either this OR 'document' file upload, not both.
        document: File upload (PDF or Image: JPG, PNG, TIFF, BMP). 
                  Provide either this OR 'document_base64', not both.
        legal_name: Legal name to match (required)
        registration_number: GSTIN to match (required)
        customer_id: Customer ID from headers (optional)
    
    Returns:
        JSON with extraction, registration_match, and name_matching
    """
   
    # Step 1: Validate that exactly one input is provided
    if not document_base64 and not document:
        input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": False}
        log_failed_request("Either 'document_base64' or 'document' file upload must be provided", input_data, customer_id, "VALIDATION_ERROR")
        raise HTTPException(
            status_code=400,
            detail="Either 'document_base64' or 'document' file upload must be provided"
        )

    if document_base64 and document:
        input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
        log_failed_request("Provide either 'document_base64' OR 'document' file upload, not both", input_data, customer_id, "VALIDATION_ERROR")
        raise HTTPException(
            status_code=400,
            detail="Provide either 'document_base64' OR 'document' file upload, not both"
        )
    
    temp_dir = tempfile.mkdtemp()
    temp_file_path = None
    
    try:
        # Step 2: Handle base64 (image OR PDF) OR file upload (image OR PDF)
        if document_base64:
            # Handle base64 - can be image OR PDF
            try:
                # Remove data URI prefix if present (e.g., "data:image/jpeg;base64,")
                if ',' in document_base64:
                    document_base64 = document_base64.split(',')[1]
                
                file_bytes = base64.b64decode(document_base64, validate=True)
            except Exception as e:
                input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
                log_failed_request("Invalid base64 string. Please provide a valid base64 encoded file.", input_data, customer_id, "VALIDATION_ERROR", e)
                raise HTTPException(
                    status_code=400,
                    detail="Invalid base64 string. Please provide a valid base64 encoded file."
                )
            
            # Detect file type by checking file signature (magic bytes)
            file_ext = None
            
            # Check for PDF signature
            if file_bytes.startswith(b'%PDF'):
                file_ext = '.pdf'
            
            # Check for JPEG signature
            elif file_bytes.startswith(b'\xff\xd8\xff'):
                file_ext = '.jpg'
            
            # Check for PNG signature
            elif file_bytes.startswith(b'\x89PNG'):
                file_ext = '.png'
            
            # Check for TIFF signatures (Intel and Motorola byte order)
            elif file_bytes.startswith(b'II*\x00') or file_bytes.startswith(b'MM\x00*'):
                file_ext = '.tiff'
            
            # Check for BMP signature
            elif file_bytes.startswith(b'BM'):
                file_ext = '.bmp'
            
            # Fallback: Try to open as image using PIL
            else:
                try:
                    img = Image.open(BytesIO(file_bytes))
                    file_ext = f'.{img.format.lower()}'
                    img.close()
                except:
                    input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
                    log_failed_request("Invalid file format. Supported formats: PDF, JPG, PNG, TIFF, BMP", input_data, customer_id, "VALIDATION_ERROR")
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid file format. Supported formats: PDF, JPG, PNG, TIFF, BMP"
                    )
            
            # Save to temp file
            temp_file_path = os.path.join(temp_dir, f"document{file_ext}")
            with open(temp_file_path, "wb") as f:
                f.write(file_bytes)
        
        else:
            # Handle file upload - can be PDF OR image
            file_ext = Path(document.filename).suffix.lower()
            
            # Validate file extension
            supported_extensions = ['.pdf', '.jpg', '.jpeg', '.png', '.tiff', '.bmp']
            if file_ext not in supported_extensions:
                input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
                log_failed_request(f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP", input_data, customer_id, "VALIDATION_ERROR")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP"
                )
            
            # Save uploaded file to temp location
            temp_file_path = os.path.join(temp_dir, document.filename)
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(document.file, buffer)
        
        # Step 3: Extract text using TextExtractor
        try:
            text_extractor = TextExtractor()
            extracted_text = text_extractor.extract_first_page(temp_file_path)
        except Exception as e:
            input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
            log_failed_request(f"Text extraction failed: {str(e)}", input_data, customer_id, "PROCESSING_ERROR", e)
            raise HTTPException(
                status_code=500,
                detail="Failed to extract text from document. The document may be corrupted, encrypted, or Tesseract OCR is not properly configured."
            )
        
        if not extracted_text or len(extracted_text.strip()) < 20:
            input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
            log_failed_request("Unable to extract sufficient text from document", input_data, customer_id, "PROCESSING_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Unable to extract sufficient text from document"
            )
        
        # Step 4: Extract GST data
        regex_extractor = RegexExtractor()
        extracted_data = regex_extractor.extract_gst_data(extracted_text)
        
        # If GSTIN not found, treat as invalid GST doc
        if not extracted_data.get("registration_number"):
            input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
            log_failed_request("Not a valid GST document", input_data, customer_id, "VALIDATION_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Not a valid GST document"
            )

        # Step 5: Compare registration numbers
        registration_match = compare_registration_numbers(
            registration_number, 
            extracted_data["registration_number"]
        )
        
        # Step 6: Name matching - Compare input legal_name against BOTH extracted names
        name_matcher = NameMatcher(threshold=90)

        # Compare input legal_name vs extracted legal_name
        legal_vs_legal = name_matcher.match(legal_name, extracted_data["legal_name"])

        # Compare input legal_name vs extracted trade_name (if available)
        legal_vs_trade = name_matcher.match(legal_name, extracted_data["trade_name"])

        # Step 7: Build FLAT response
        response = {
            "legal_name": extracted_data["legal_name"],
            "trade_name": extracted_data["trade_name"],
            "registration_number": extracted_data["registration_number"],
            "type_of_registration": extracted_data["type_of_registration"],
            "validity_from": extracted_data["validity_from"],
            "validity_to": extracted_data["validity_to"],
            "registration_number_match": "yes" if registration_match else "no",
            "legal_name_score": legal_vs_legal["score"],      # Always present, Input legal_name vs Extracted legal
            "trade_name_score": legal_vs_trade["score"]       # Always present (None if trade_name is "0") Input legal_name vs Extracted trade
        }
        
        return JSONResponse(content=response)
    
    except HTTPException as he:
        raise he
    except Exception as e:
        input_data = {"legal_name": legal_name, "registration_number": registration_number, "document_provided": True}
        log_failed_request(f"Processing error: {str(e)}", input_data, customer_id, "PROCESSING_ERROR", e)
        raise HTTPException(status_code=500, detail=f"Processing error: {str(e)}")
    finally:
        try:
            shutil.rmtree(temp_dir)
        except:
            pass
        
        # Force cleanup for base64 processing
        if document_base64:
            try:
                del file_bytes
            except:
                pass
        
        gc.collect()

# ==================== RUN THE APP ====================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)