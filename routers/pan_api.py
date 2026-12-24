from fastapi import File, UploadFile, Form, HTTPException, APIRouter, Header
from fastapi.responses import JSONResponse
from typing import Optional
import shutil
from pathlib import Path
import os
import tempfile
import re
from typing import Dict
from PIL import Image
import PyPDF2
from pdf2image import convert_from_path
from datetime import datetime
import numpy as np
from rapidfuzz import fuzz
import base64
from io import BytesIO
import easyocr
import torch
import gc
import logging
import json
from aiofiles import open as aio_open

# ==================== GLOBAL EASYOCR INSTANCE ====================
# Initialize EasyOCR ONCE when module loads (not per request)
#print("Initializing EasyOCR (this may take 10-30 seconds)...")
easyocr_extractor = None 

def get_easyocr_extractor():
    global easyocr_extractor
    if easyocr_extractor is None:
        easyocr_extractor = EasyOCRExtractor()
    return easyocr_extractor

# ==================== LOGGING CONFIGURATION ====================

log_dir = "logs"
if not os.path.exists(log_dir):
    os.makedirs(log_dir)

failed_logger = logging.getLogger("pan_failed_requests")
failed_logger.setLevel(logging.ERROR)

failed_handler = logging.FileHandler(
    os.path.join(log_dir, "pan_logs.jsonl"),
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
            "name": input_data.get("name", "N/A"),
            "permanent_account_number": input_data.get("permanent_account_number", "N/A"),
            "document_provided": input_data.get("document_provided", False),
        },
        "exception": str(exception) if exception else None
    }
    failed_logger.error(json.dumps(log_message))

    for handler in failed_logger.handlers:
        handler.flush()
        
# pan_router.py
router = APIRouter(
    prefix="/pan_api",
    tags=["PAN"]
)

# ==================== KEEP YOUR EXISTING CLASSES (WITH EASYOCR FOR PAN) ====================

class EasyOCRExtractor:
    """Extract text using EasyOCR"""

    def __init__(self):
        # Auto-detect GPU availability
        gpu_available = torch.cuda.is_available()
        self.reader = easyocr.Reader(['en'], gpu=gpu_available)
        #print(f"EasyOCR ready! (GPU: {'Enabled' if gpu_available else 'Disabled'})")

    def _extract_from_pdf(self, pdf_path: str) -> str:
        """Extract text from PDF - HYBRID: PyPDF2 first + EasyOCR"""
        images = None
        try:
            # STEP 1: PyPDF2 - fast text extraction for text-based PDFs
            pypdf_text = ""
            try:
                with open(pdf_path, 'rb') as f:
                    pdf_reader = PyPDF2.PdfReader(f)
                    if len(pdf_reader.pages) > 0:
                        pypdf_text = pdf_reader.pages[0].extract_text() or ""
            except:
                pypdf_text = ""

            # FAST PATH: If PyPDF2 got enough text, skip EasyOCR entirely
            if len(pypdf_text.strip()) > 100:
                return pypdf_text
                
            # STEP 2: EasyOCR - always runs, handles scanned PDFs
            ocr_text = ""
            try:
                images = convert_from_path(
                    pdf_path,
                    first_page=1,
                    last_page=1,
                    dpi=300  
                )
                if images:
                    # Convert PIL Image to numpy array for EasyOCR
                    img_array = np.array(images[0])
                    # Run EasyOCR on the numpy array
                    results = self.reader.readtext(img_array, detail=0)
                    ocr_text = '\n'.join(results) if results else ""
            except Exception as e:
                raise Exception(f"Poppler/EasyOCR failed: {str(e)}")  

            # STEP 3: Combine both
            combined = pypdf_text + "\n" + ocr_text
            #print(f"combined text:{combined}")
            return combined.strip()

        except Exception as e:
            raise Exception(f"PDF extraction failed: {str(e)}")
        finally:
            if images:
                for img in images:
                    img.close()
    
    def extract_text(self, file_path: str) -> str:
        """Extract text from image or PDF"""
        
        # Check file extension
        file_ext = Path(file_path).suffix.lower()
        
        # If PDF, convert to image first
        if file_ext == '.pdf':
            return self._extract_from_pdf(file_path)
        
        # If image, extract directly
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            try:
                results = self.reader.readtext(file_path, detail=0)
                
                if not results:
                    return ""
                
                # Join all lines with newline
                text = '\n'.join(results)
                #print(f"easy ocr pdf/img text:{text}")
                return text
            except Exception as e:
                raise Exception(f"EasyOCR failed on image: {str(e)}")  
        else:
            return ""


class PANExtractor:
    """Extract PAN card data using regex - EasyOCR version"""
    
    @staticmethod
    def clean_pan_ocr_errors(text: str) -> str:
        """Fix common OCR errors in PAN number format"""
        # PAN format: AAAAA9999A (5 letters + 4 digits + 1 letter)
        # Find potential PAN patterns (allowing OCR errors)
        potential_pan = r'\b([A-Z0-9]{10})\b'
        
        def fix_pan_format(match):
            pan = match.group(1)
            if len(pan) != 10:
                return pan
            
            # Positions 0-4 and 9 should be LETTERS
            # Positions 5-8 should be DIGITS
            fixed = list(pan)
            
            # Fix first 5 positions (should be letters)
            for i in range(5):
                if fixed[i].isdigit():
                    # Common digit → letter conversions
                    if fixed[i] == '0':
                        fixed[i] = 'O'
                    elif fixed[i] == '1':
                        fixed[i] = 'I'
                    elif fixed[i] == '5':
                        fixed[i] = 'S'
                    elif fixed[i] == '8':
                        fixed[i] = 'B'
            
            # Fix positions 5-8 (should be digits)
            for i in range(5, 9):
                if fixed[i].isalpha():
                    # Common letter → digit conversions
                    if fixed[i] == 'O':
                        fixed[i] = '0'
                    elif fixed[i] == 'I' or fixed[i] == 'L':
                        fixed[i] = '1'
                    elif fixed[i] == 'S':
                        fixed[i] = '5'
                    elif fixed[i] == 'B':
                        fixed[i] = '8'
                    elif fixed[i] == 'Z':
                        fixed[i] = '2'
            
            # Fix last position (should be letter)
            if fixed[9].isdigit():
                if fixed[9] == '0':
                    fixed[9] = 'O'
                elif fixed[9] == '1':
                    fixed[9] = 'I'
                elif fixed[9] == '5':
                    fixed[9] = 'S'
                elif fixed[9] == '8':
                    fixed[9] = 'B'
            
            return ''.join(fixed)
        
        # Apply fix to all potential PANs in text
        cleaned_text = re.sub(potential_pan, fix_pan_format, text)
        return cleaned_text

    @staticmethod
    def extract(text: str) -> Dict:
        """Extract PAN data"""
        data = {
            "permanent_account_number": None,
            "name": None,
            "date_of_incorporation": None
        }
        
        text_upper = text.upper()
                
        # Clean OCR errors in PAN format (position-aware)
        pan_text = PANExtractor.clean_pan_ocr_errors(text_upper)
        
        # Extract PAN - Simple, strict pattern
        pan_pattern = r'\b([A-Z]{5}[0-9]{4}[A-Z])\b'
        pan_match = re.search(pan_pattern, pan_text)
        
        if pan_match:
            data["permanent_account_number"] = pan_match.group(1)
        
        # Extract Name - IMPROVED patterns to avoid capturing extra text
        name_patterns = [
            # Pattern 1: NAME / Name <value> before Date or PAN
            r'NAME\s*/?\s*Name\s*[:\-]?\s*([A-Z][A-Z\s.&\-]{3,80}?)(?=\s*(?:DATE\s+OF|PERMANENT\s+ACCOUNT|[A-Z]{5}[0-9]{4}[A-Z]|\n))',
            # Pattern 2: NAME only (OCR may miss "Name" label formatting)
            r'NAME\s+([A-Z][A-Z\s.&\-]{3,80}?)(?=\s*(?:DATE\s+OF|PERMANENT\s+ACCOUNT|[A-Z]{5}[0-9]{4}[A-Z]|\n))',
            # Pattern 3: NAME: format
            r'NAME\s*:\s*([A-Z][A-Z\s.&\-]{3,80}?)(?=\s*(?:DATE\s+OF|PERMANENT\s+ACCOUNT|[A-Z]{5}[0-9]{4}[A-Z]|\n))',
        ]

        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                # Clean up name - remove trailing "AA" or similar
                name = re.sub(r'\s+AA$', '', name)
                name = re.sub(r'\s+', ' ', name)
                
                if len(name) > 2:
                    data["name"] = name
                    break
        
        # Extract Date - IMPROVED patterns
        date_patterns = [
            # Pattern 1: Date of Incorporation/Formation
            r'DATE\s+OF\s+(?:INCORPORATION|FORMATION)[:\s]*(\d{2}[/-]\d{2}[/-]\d{4})',
            # Pattern 2: Just date after keywords
            r'(?:INCORPORATION|FORMATION)[:\s]*(\d{2}[/-]\d{2}[/-]\d{4})',
            # Pattern 3: Any DD/MM/YYYY or DD-MM-YYYY format
            r'(\d{2}[/-]\d{2}[/-]\d{4})',
        ]
        
        for pattern in date_patterns:
            date_match = re.search(pattern, text_upper)
            if date_match:
                date_str = date_match.group(1)
                data["date_of_incorporation"] = PANExtractor.normalize_date(date_str)
                break
        
        return data

    @staticmethod
    def normalize_date(date_str: str) -> str:
        """Normalize date to DD/MM/YYYY format"""
        try:
            formats = ['%d/%m/%Y', '%d-%m-%Y', '%d %m %Y']
            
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

        # Step 2: Remove M/S, M/s prefixes
        name = re.sub(r'^m/s\.?\s*', '', name)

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
        if not input_name or not extracted_name or extracted_name is None:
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

def normalize_pan_number(pan_num: str) -> str:
    """Normalize PAN number by removing spaces, dashes, and converting to uppercase"""
    if not pan_num:
        return ""
    # Remove spaces, dashes, and convert to uppercase
    return re.sub(r'[\s\-]', '', pan_num.upper())


def compare_pan_numbers(input_pan: str, extracted_pan: str) -> bool:
    """Compare two PAN numbers with minor formatting tolerance"""
    # Normalize both
    norm_input = normalize_pan_number(input_pan)
    norm_extracted = normalize_pan_number(extracted_pan)
    
    # Simple comparison
    return norm_input == norm_extracted


# ==================== PAN API ENDPOINT ROUTER ====================

@router.post("/process")
async def process_pan_document(
    document_base64: Optional[str] = Form(None),  # For both images AND PDFs as base64
    document: Optional[UploadFile] = File(None),  # For both PDF and Image file uploads
    name: str = Form(...),
    permanent_account_number: str = Form(...),
    customer_id: Optional[str] = Header(None),
):
    """
    Process PAN Card and extract data with matching
    
    Args:
        document_base64: Base64 encoded file (PDF or Image: JPG, PNG, TIFF, BMP). 
                         Provide either this OR 'document' file upload, not both.
        document: File upload (PDF or Image: JPG, PNG, TIFF, BMP). 
                  Provide either this OR 'document_base64', not both.
        name: Name to match (required)
        permanent_account_number: PAN number to match (required)
        customer_id: Customer ID from headers (optional)
    
    Returns:
        JSON with extraction, pan_match, and name_matching
    """
    
    # Step 1: Validate that exactly one input is provided
    if not document_base64 and not document:
        input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": False}
        log_failed_request("Either 'document_base64' or 'document' file upload must be provided", input_data, customer_id, "VALIDATION_ERROR")
        raise HTTPException(
            status_code=400,
            detail="Either 'document_base64' or 'document' file upload must be provided"
        )
    
    if document_base64 and document:
        input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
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
                input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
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
                    input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
                    log_failed_request("Invalid file format. Supported formats: PDF, JPG, PNG, TIFF, BMP", input_data, customer_id, "VALIDATION_ERROR")
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid file format. Supported formats: PDF, JPG, PNG, TIFF, BMP"
                    )
            
            # Save to temp file
            temp_file_path = os.path.join(temp_dir, f"document{file_ext}")
            async with aio_open(temp_file_path, "wb") as f:
                await f.write(file_bytes)
        
        else:
            # Handle file upload - can be PDF OR image
            file_ext = Path(document.filename).suffix.lower()
            
            # Validate file extension
            supported_extensions = ['.pdf', '.jpg', '.jpeg', '.png', '.tiff', '.bmp']
            if file_ext not in supported_extensions:
                input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
                log_failed_request(f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP", input_data, customer_id, "VALIDATION_ERROR")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP"
                )
            
            # Save uploaded file to temp location
            temp_file_path = os.path.join(temp_dir, document.filename)
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(document.file, buffer) 
        
        # Step 3: Extract text using EasyOCR (IMPORTANT: PAN uses EasyOCR)
        try:
            easyocr_extractor = get_easyocr_extractor()
            extracted_text = easyocr_extractor.extract_text(temp_file_path)
        except Exception as e:
            input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
            log_failed_request(f"Text extraction failed: {str(e)}", input_data, customer_id, "PROCESSING_ERROR", e)
            raise HTTPException(
                status_code=500,
                detail="Failed to extract text from document. The document may be corrupted, encrypted, or EasyOCR/Poppler is not properly configured."
            )
        
        if not extracted_text or len(extracted_text.strip()) < 20:
            input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
            log_failed_request("Unable to extract sufficient text from document", input_data, customer_id, "PROCESSING_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Unable to extract sufficient text from document"
            )
        
        # Step 4: Extract PAN data
        extracted_data = PANExtractor.extract(extracted_text)
        
        # If PAN number not found, treat as invalid PAN card
        if not extracted_data.get("permanent_account_number"):
            input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
            log_failed_request("Not a valid PAN Card", input_data, customer_id, "VALIDATION_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Not a valid PAN Card"
            )

        # Step 5: Compare PAN numbers (simple comparison with formatting tolerance)
        pan_match = compare_pan_numbers(
            permanent_account_number, 
            extracted_data["permanent_account_number"]
        )
        
        # Step 6: Name matching using fuzzy logic
        name_matcher = NameMatcher(threshold=90)
        
        # Match name
        name_match = name_matcher.match(name, extracted_data["name"])
        
        # Step 7: Build FLAT response
        response = {
            "permanent_account_number": extracted_data["permanent_account_number"],
            "name": extracted_data["name"],
            "date_of_incorporation": extracted_data["date_of_incorporation"],
            "permanent_account_number_match": "yes" if pan_match else "no",
            "name_match_score": name_match["score"]
        }
        
        return JSONResponse(content=response)
    
    except HTTPException as he:
        raise he
    except Exception as e:
        input_data = {"name": name, "permanent_account_number": permanent_account_number, "document_provided": True}
        log_failed_request(f"Processing error: {str(e)}", input_data, customer_id, "PROCESSING_ERROR", e)
        raise HTTPException(status_code=500, detail=f"Processing error: {str(e)}")
    finally:
        # Cleanup temporary files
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