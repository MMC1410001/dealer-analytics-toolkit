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
import base64
from io import BytesIO
import platform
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

failed_logger = logging.getLogger("udyam_failed_requests")
failed_logger.setLevel(logging.ERROR)

failed_handler = logging.FileHandler(
    os.path.join(log_dir, "udyam_logs.jsonl"),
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
    log_message = {
        "timestamp": datetime.now().strftime('%d-%m-%Y %H:%M:%S'),
        "customer_id": customer_id or "N/A",
        "error_type": error_type,
        "error_detail": error_detail,
        "input_data": {
            "name_of_enterprise": input_data.get("name_of_enterprise", "N/A"),
            "udyam_registration_number": input_data.get("udyam_registration_number", "N/A"),
            "document_provided": input_data.get("document_provided", False),
        },
        "exception": str(exception) if exception else None
    }
    failed_logger.error(json.dumps(log_message))

    for handler in failed_logger.handlers:
        handler.flush()

# udyam_router.py
router = APIRouter(
    prefix="/udyam_api",
    tags=["Udyam"]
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
    def extract_udyam_data(text: str) -> Dict:
        """Extract key fields from Udyam Registration Certificate"""

        data = {
            "udyam_registration_number": None,
            "name_of_enterprise": None,
            "date_of_udyam_registration": None
        }

        BUSINESS_TERMS = [
        "PRIVATE", "LIMITED", "LLP", "ENTERPRISE", "ENTERPRISES",
        "INDUSTRIES", "INDUSTRY", "SERVICES", "TECHNOLOGIES",
        "SOLUTIONS", "SYSTEMS", "INTERNATIONAL", "GLOBAL",
        "FOUNDATION", "CORPORATION", "COMPANY", "INDIA"
        ]

        def fix_ocr_splits(name: str) -> str:
            """
            Fix OCR word splits ONLY for known business terms
            Example: 'PRIV ATE' -> 'PRIVATE'
            """
            for term in BUSINESS_TERMS:
                pattern = r'\b' + r'\s*'.join(term) + r'\b'
                name = re.sub(pattern, term, name)
            return name

        # TEXT NORMALIZATION (SAFE)
        text_upper = text.upper()

        # Fix line-break splits ONLY (PRIVATE\nLIMITED, etc.)
        text_upper = re.sub(
            r'(?<=\w)\s*\n\s*(?=\w)', ' ', text_upper
        )

        # Collapse excessive spaces
        text_upper = re.sub(r'\s{2,}', ' ', text_upper)

        # UDYAM REGISTRATION NUMBER
        udyam_patterns = [
            r'UDYAM-[A-Z]{2}-\d{2}-\d{7}',
            r'UDYAM\s+REGISTRATION\s+NUMBER\s*:?\s*(UDYAM-[A-Z]{2}-\d{2}-\d{7})',
            r'(?:REGISTRATION\s+NUMBER|REG\s*\.?\s*NO)\s*:?\s*(UDYAM-[A-Z]{2}-\d{2}-\d{7})',
            r'UDY[A-Z]*\s*-?\s*([A-Z]{2})\s*-?\s*(\d{2})\s*-?\s*(\d{7})'
        ]

        for pattern in udyam_patterns:
            match = re.search(pattern, text_upper)
            if match:
                if match.lastindex == 3:
                    data["udyam_registration_number"] = (
                        f"UDYAM-{match.group(1)}-{match.group(2)}-{match.group(3)}"
                    )
                else:
                    data["udyam_registration_number"] = match.group(0)
                break

        # NAME OF ENTERPRISE (ROBUST)
        name_pattern = (
            r'NAME\s+OF\s+ENTERPRISE\s*:?\s*'
            r'((?:M/S\s+)?[A-Z][A-Z\s\.\,&\-/]{5,200})'
            r'(?=\s+(?:TYPE\s+OF\s+ENTERPRISE|'
            r'MAJOR\s+ACTIVITY|'
            r'ADDRESS|'
            r'DATE\s+OF\s+UDYAM|'
            r'UDYAM\s+REGISTRATION|'
            r'$))'
        )

        name_match = re.search(name_pattern, text_upper, re.DOTALL)
        if name_match:
            name = name_match.group(1)
            name = re.sub(r'\s{2,}', ' ', name).strip()
            # SAFE OCR repair
            name = fix_ocr_splits(name)
            data["name_of_enterprise"] = name
        
        # DATE OF REGISTRATION
        date_patterns = [
            r'DATE\s+OF\s+UDYAM\s+REGISTRATION\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'UDYAM\s+REGISTRATION\s+DATE\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'REGISTERED\s+ON\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'REGISTRATION\s+DATE\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})'
        ]

        for pattern in date_patterns:
            date_match = re.search(pattern, text_upper)
            if date_match:
                data["date_of_udyam_registration"] = RegexExtractor.normalize_date(
                    date_match.group(1)
                )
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

def normalize_udyam_number(udyam_num: str) -> str:
    """Normalize Udyam number by removing spaces, dashes, and converting to uppercase"""
    if not udyam_num:
        return ""
    # Remove spaces, dashes, and convert to uppercase
    return re.sub(r'[\s\-]', '', udyam_num.upper())


def compare_udyam_numbers(input_udyam: str, extracted_udyam: str) -> bool:
    """Compare two Udyam registration numbers with minor formatting tolerance"""
    # Normalize both
    norm_input = normalize_udyam_number(input_udyam)
    norm_extracted = normalize_udyam_number(extracted_udyam)
    
    # Simple comparison
    return norm_input == norm_extracted


# ==================== UDYAM API ENDPOINT ROUTER ====================

@router.post("/process")
async def process_udyam_document(
    document_base64: Optional[str] = Form(None),  # For both images AND PDFs as base64
    document: Optional[UploadFile] = File(None),  # For both PDF and Image file uploads
    name_of_enterprise: str = Form(...),
    udyam_registration_number: str = Form(...),
    customer_id: Optional[str] = Header(None),
):
    """
    Process Udyam document and extract data with matching
    
    Args:
        document_base64: Base64 encoded file (PDF or Image: JPG, PNG, TIFF, BMP). 
                         Provide either this OR 'document' file upload, not both.
        document: File upload (PDF or Image: JPG, PNG, TIFF, BMP). 
                  Provide either this OR 'document_base64', not both.
        name_of_enterprise: Enterprise name to match (required)
        udyam_registration_number: Udyam number to match (required)
        customer_id: Customer ID from headers (optional)
    
    Returns:
        JSON with extraction, registration_match, and name_matching
    """
    
    # Step 1: Validate that exactly one input is provided
    if not document_base64 and not document:
        input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": False}
        log_failed_request("Either 'document_base64' or 'document' file upload must be provided", input_data, customer_id, "VALIDATION_ERROR")
        raise HTTPException(
            status_code=400,
            detail="Either 'document_base64' or 'document' file upload must be provided"
        )
    
    if document_base64 and document:
        input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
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
                input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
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
                    input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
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
                input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
                log_failed_request(f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP", input_data, customer_id, "VALIDATION_ERROR")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP"
                )
            
            # Save uploaded file to temp location
            temp_file_path = os.path.join(temp_dir, document.filename)
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(document.file, buffer)
        
        # Step 3: Extract text using TextExtractor (Tesseract only for Udyam)
        try:
            text_extractor = TextExtractor()
            extracted_text = text_extractor.extract_first_page(temp_file_path)
        except Exception as e:
            input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
            log_failed_request(f"Text extraction failed: {str(e)}", input_data, customer_id, "PROCESSING_ERROR", e)
            raise HTTPException(
                status_code=500,
                detail="Failed to extract text from document. The document may be corrupted, encrypted, or Tesseract OCR is not properly configured."
            )
        
        if not extracted_text or len(extracted_text.strip()) < 20:
            input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
            log_failed_request("Unable to extract sufficient text from document", input_data, customer_id, "PROCESSING_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Unable to extract sufficient text from document"
            )
        
        # Step 4: Extract Udyam data
        regex_extractor = RegexExtractor()
        extracted_data = regex_extractor.extract_udyam_data(extracted_text)
        
        # If Udyam number not found, treat as invalid Udyam doc
        if not extracted_data.get("udyam_registration_number"):
            input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
            log_failed_request("Not a valid Udyam document", input_data, customer_id, "VALIDATION_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Not a valid Udyam document"
            )

        # Step 5: Compare Udyam registration numbers (simple comparison with formatting tolerance)
        registration_match = compare_udyam_numbers(
            udyam_registration_number, 
            extracted_data["udyam_registration_number"]
        )
        
        # Step 6: Name matching using fuzzy logic
        name_matcher = NameMatcher(threshold=90)
        
        # Match name_of_enterprise
        enterprise_name_match = name_matcher.match(name_of_enterprise, extracted_data["name_of_enterprise"])
        
        # Step 7: Build FLAT response
        response = {
            "udyam_registration_number": extracted_data["udyam_registration_number"],
            "name_of_enterprise": extracted_data["name_of_enterprise"],
            "date_of_udyam_registration": extracted_data["date_of_udyam_registration"],
            "udyam_registration_number_match": "yes" if registration_match else "no",
            "name_of_enterprise_match_score": enterprise_name_match["score"]
        }
        
        return JSONResponse(content=response)
    
    except HTTPException as he:
        raise he
    except Exception as e:
        input_data = {"name_of_enterprise": name_of_enterprise, "udyam_registration_number": udyam_registration_number, "document_provided": True}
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