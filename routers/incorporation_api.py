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

failed_logger = logging.getLogger("incorporation_failed_requests")
failed_logger.setLevel(logging.ERROR)

failed_handler = logging.FileHandler(
    os.path.join(log_dir, "incorporation_logs.jsonl"),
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
            "name_of_vendor": input_data.get("name_of_vendor", "N/A"),
            "corporate_identity_number": input_data.get("corporate_identity_number", "N/A"),
            "permanent_account_number": input_data.get("permanent_account_number", "N/A"),
            "document_provided": input_data.get("document_provided", False),
        },
        "exception": str(exception) if exception else None
    }
    failed_logger.error(json.dumps(log_message))

    for handler in failed_logger.handlers:
        handler.flush()
        
# incorporation_router.py
router = APIRouter(
    prefix="/incorporation_api",
    tags=["Incorporation"]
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
    def extract_incorporation_data(text: str) -> Dict:
        """Extract data from Certificate of Incorporation"""
        data = {
            "name_of_vendor": None,
            "date_of_incorporation": None,
            "corporate_identity_number": None,  
            "permanent_account_number": None   
        }
        
        text_upper = text.upper()
        
        # Extract Company Name
        name_patterns = [
            r'(?:NAME\s+OF\s+COMPANY|COMPANY\s+NAME)\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100}?)(?:\s+CIN|\s+CORPORATE|\s+LIMITED|\s+PRIVATE|\n)',
            # IMPROVED: Handle "ts incorporated" or "is incorporated" or just "IS"
            r'HEREBY\s+CERTIFY\s+THAT\s+([A-Z][A-Z\s\.\,\&\-]{3,100}?)(?:\s+(?:TS|IS)\s+INCORPORATED|\s+(?:IS|HAS\s+BEEN))',
            r'CERTIFY\s+THAT\s+([A-Z][A-Z\s\.\,\&\-]{3,100}?)\s+(?:TS|IS)',
            r'INCORPORATION\s+OF\s+([A-Z][A-Z\s\.\,\&\-]{3,100}?)(?:\s+UNDER|\s+IN)',
        ]
        
        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                name = re.sub(r'\s+', ' ', name)
                if len(name) > 3:
                    data["name_of_vendor"] = name
                    break
        
        # Extract CIN
        cin_patterns = [
            # Pattern 1: With label
            r'(?:CIN|CORPORATE\s+IDENTITY\s+NUMBER|IDENTITY\s+NUMBER)\s*:?\s*([A-Z]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})',
            # Pattern 2: Direct 21-character alphanumeric (CIN format)
            r'\b([A-Z]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})\b',
            # Pattern 3: Same as above /b removed
            r'([A-Z]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})',
            # Pattern 4: With "IS" keyword (from your document)
            r'(?:NUMBER\s+OF\s+THE\s+COMPANY\s+IS|COMPANY\s+IS)\s+([A-Z]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})',
        ]
        
        # Remove ALL spaces from entire text
        text_no_spaces = re.sub(r'\s+', '', text_upper) 

        for pattern in cin_patterns:
            cin_match = re.search(pattern, text_no_spaces)  # Search ONLY on space-removed text
            if cin_match:
                cin_value = re.sub(r'\s+', '', cin_match.group(1).strip())
                # Validate: CIN must be exactly 21 characters
                if len(cin_value) == 21:
                    data["corporate_identity_number"] = cin_value
                    #print(f"CIN extracted: {cin_value}")
                    break

        # for pattern in cin_patterns:
        #     cin_match = re.search(pattern, text_upper)
        #     if cin_match:
        #         cin_value = cin_match.group(1).strip()
        #         # Validate: CIN must be exactly 21 characters
        #         if len(cin_value) == 21:
        #             data["corporate_identity_number"] = cin_value
        #             #print(f"CIN extracted: {cin_value}") 
        #             break            

        # Extract PAN 
        pan_patterns = [
            # Pattern 1: With label
            r'(?:PAN|PERMANENT\s+ACCOUNT\s+NUMBER|ACCOUNT\s+NUMBER)\s*(?:\(PAN\))?\s*(?:OF\s+THE\s+COMPANY\s+IS)?\s*:?\s*([A-Z]{5}\d{4}[A-Z])',
            # Pattern 2: Direct 10-character alphanumeric (PAN format)
            r'\b([A-Z]{5}\d{4}[A-Z])\b',
            # Pattern 3: With "IS" keyword
            r'(?:PAN.*?IS|NUMBER.*?IS)\s+([A-Z]{5}\d{4}[A-Z])',
        ]
        
        for pattern in pan_patterns:
            pan_match = re.search(pattern, text_upper)
            if pan_match:
                pan_value = pan_match.group(1).strip()
                # Validate: PAN must be exactly 10 characters
                if len(pan_value) == 10:
                    data["permanent_account_number"] = pan_value
                    #print(f"PAN extracted: {pan_value}")  
                    break
        
        # Extract Date - check word format first, then numeric
        word_date_pattern = r'(\w+)\s+DAY\s+OF\s+(\w+)\s+((?:ONE|TWO)\s+THOUSAND\s+(?:AND\s+)?[\w\s]+)'
        word_match = re.search(word_date_pattern, text_upper)
        
        if word_match:
            day_word = word_match.group(1)
            month_word = word_match.group(2)
            year_word = word_match.group(3)
            
            date_str = RegexExtractor.convert_word_date_to_numeric(day_word, month_word, year_word)
            if date_str and date_str != "0":
                data["date_of_incorporation"] = date_str
        else:
            # Numeric date patterns
            date_patterns = [
                r'(?:DATE\s+OF\s+INCORPORATION|INCORPORATION\s+DATE)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
                r'DATED?\s+(?:THE\s+)?(\d{1,2}(?:ST|ND|RD|TH)?\s+[A-Z]+\s+\d{4})',
                r'(\d{2}[/-]\d{2}[/-]\d{4})',
            ]
            
            for pattern in date_patterns:
                date_match = re.search(pattern, text_upper)
                if date_match:
                    date_str = date_match.group(1)
                    data["date_of_incorporation"] = RegexExtractor.normalize_date(date_str)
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
    
    @staticmethod
    def convert_word_date_to_numeric(day_word: str, month_word: str, year_word: str) -> str:
        """Convert date written in words to DD/MM/YYYY format"""
        try:
            day_map = {
                'FIRST': 1, 'SECOND': 2, 'THIRD': 3, 'FOURTH': 4, 'FIFTH': 5,
                'SIXTH': 6, 'SEVENTH': 7, 'EIGHTH': 8, 'NINTH': 9, 'TENTH': 10,
                'ELEVENTH': 11, 'TWELFTH': 12, 'THIRTEENTH': 13, 'FOURTEENTH': 14,
                'FIFTEENTH': 15, 'SIXTEENTH': 16, 'SEVENTEENTH': 17, 'EIGHTEENTH': 18,
                'NINETEENTH': 19, 'TWENTIETH': 20, 'TWENTY-FIRST': 21, 'TWENTY-SECOND': 22,
                'TWENTY-THIRD': 23, 'TWENTY-FOURTH': 24, 'TWENTY-FIFTH': 25, 'TWENTY-SIXTH': 26,
                'TWENTY-SEVENTH': 27, 'TWENTY-EIGHTH': 28, 'TWENTY-NINTH': 29, 'THIRTIETH': 30,
                'THIRTY-FIRST': 31
            }
            
            month_map = {
                'JANUARY': 1, 'FEBRUARY': 2, 'MARCH': 3, 'APRIL': 4, 'MAY': 5, 'JUNE': 6,
                'JULY': 7, 'AUGUST': 8, 'SEPTEMBER': 9, 'OCTOBER': 10, 'NOVEMBER': 11, 'DECEMBER': 12
            }
            
            year_text = year_word.upper()
            year = 0

            if 'TWO THOUSAND' in year_text:
                year = 2000
                remaining = year_text.replace('TWO THOUSAND', '').replace('AND', '').strip()
                
                # Pre-sorted list (longest first) to avoid matching 'SEVEN' inside 'SEVENTEEN'
                ones_list = [
                    ('TWENTY-FIVE', 25), ('TWENTY-FOUR', 24), ('TWENTY-THREE', 23), ('TWENTY-TWO', 22),
                    ('TWENTY-ONE', 21), ('NINETEEN', 19), ('EIGHTEEN', 18), ('SEVENTEEN', 17),
                    ('SIXTEEN', 16), ('FIFTEEN', 15), ('FOURTEEN', 14), ('THIRTEEN', 13),
                    ('TWELVE', 12), ('ELEVEN', 11), ('TWENTY', 20), ('EIGHT', 8),
                    ('SEVEN', 7), ('NINE', 9), ('FOUR', 4), ('FIVE', 5),
                    ('THREE', 3), ('SIX', 6), ('TEN', 10), ('TWO', 2), ('ONE', 1)
                ]
                
                # Check each word in order (no sorting needed at runtime)
                for word, num in ones_list:
                    if word in remaining:
                        year += num
                        break
                        
            day = day_map.get(day_word.upper(), 0)
            month = month_map.get(month_word.upper(), 0)
            
            if day and month and year:
                return f"{day:02d}/{month:02d}/{year}"
            
            return "0"
        except:
            return "0"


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

def normalize_cin(cin: str) -> str:
    """Normalize CIN by removing spaces and converting to uppercase"""
    if not cin:
        return ""
    return re.sub(r'[\s\-]', '', cin.upper())

def normalize_pan(pan: str) -> str:
    """Normalize PAN by removing spaces and converting to uppercase"""
    if not pan:
        return ""
    return re.sub(r'[\s\-]', '', pan.upper())

def calculate_match_code(input_cin: str, extracted_cin: str, 
                                   input_pan: str, extracted_pan: str) -> int:
    """
    Calculate match code based on CIN and PAN matching
    
    Returns:
        0: Both not matching
        1: Only CIN matching
        2: Only PAN matching
        3: Both matching
    """
    # Normalize
    norm_input_cin = normalize_cin(input_cin)
    norm_extracted_cin = normalize_cin(extracted_cin)
    norm_input_pan = normalize_pan(input_pan)
    norm_extracted_pan = normalize_pan(extracted_pan)
    
    # Compare
    cin_match = norm_input_cin == norm_extracted_cin
    pan_match = norm_input_pan == norm_extracted_pan
    
    # Calculate code
    if cin_match and pan_match:
        return 3  # Both matching
    elif cin_match and not pan_match:
        return 1  # Only CIN matching
    elif not cin_match and pan_match:
        return 2  # Only PAN matching
    else:
        return 0  # Both not matching

# ==================== INCORPORATION API ENDPOINT ROUTER ====================

@router.post("/process")
async def process_incorporation_document(
    document_base64: Optional[str] = Form(None),  # For both images AND PDFs as base64
    document: Optional[UploadFile] = File(None),  # For both PDF and Image file uploads
    name_of_vendor: str = Form(...),
    corporate_identity_number: str = Form(...),  
    permanent_account_number: str = Form(...),
    customer_id: Optional[str] = Header(None),
):
    """
    Process Certificate of Incorporation and extract data with matching
    
    Args:
        document_base64: Base64 encoded file (PDF or Image: JPG, PNG, TIFF, BMP). 
                         Provide either this OR 'document' file upload, not both.
        document: File upload (PDF or Image: JPG, PNG, TIFF, BMP). 
                  Provide either this OR 'document_base64', not both.
        name_of_vendor: Company name to match (required)
        corporate_identity_number: CIN to verify (required)
        permanent_account_number: PAN to verify (required)
        customer_id: Customer ID from headers (optional)
    
    Returns:
        JSON with extraction and name_matching
    """
     
    # Step 1: Validate that exactly one input is provided
    if not document_base64 and not document:
        input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": False}
        log_failed_request("Either 'document_base64' or 'document' file upload must be provided", input_data, customer_id, "VALIDATION_ERROR")
        raise HTTPException(
            status_code=400,
            detail="Either 'document_base64' or 'document' file upload must be provided"
        )
    
    if document_base64 and document:
        input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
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
                input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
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
                    input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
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
                input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
                log_failed_request(f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP", input_data, customer_id, "VALIDATION_ERROR")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP"
                )
            
            # Save uploaded file to temp location
            temp_file_path = os.path.join(temp_dir, document.filename)
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(document.file, buffer)
        
        # Step 3: Extract text using TextExtractor (Tesseract only for Incorporation)
        try:
            text_extractor = TextExtractor()
            extracted_text = text_extractor.extract_first_page(temp_file_path)
        except Exception as e:
            input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
            log_failed_request(f"Text extraction failed: {str(e)}", input_data, customer_id, "PROCESSING_ERROR", e)
            raise HTTPException(
                status_code=500,
                detail="Failed to extract text from document. The document may be corrupted, encrypted, or Tesseract OCR is not properly configured."
            )
        
        if not extracted_text or len(extracted_text.strip()) < 20:
            input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
            log_failed_request("Unable to extract sufficient text from document", input_data, customer_id, "PROCESSING_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Unable to extract sufficient text from document"
            )
        
        # Step 4: Extract Incorporation data
        regex_extractor = RegexExtractor()
        extracted_data = regex_extractor.extract_incorporation_data(extracted_text)
        
        # If company name not found, treat as invalid Incorporation doc
        if not extracted_data.get("name_of_vendor"):
            input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
            log_failed_request("Not a valid Certificate of Incorporation document", input_data, customer_id, "VALIDATION_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Not a valid Certificate of Incorporation document"
            )

        # Step 5: Calculate match code (CIN & PAN)
        match_code = calculate_match_code(
            corporate_identity_number,
            extracted_data["corporate_identity_number"] if extracted_data["corporate_identity_number"] else "",  
            permanent_account_number,
            extracted_data["permanent_account_number"] if extracted_data["permanent_account_number"] else ""   
        )

        # Step 6: Name matching using fuzzy logic
        name_matcher = NameMatcher(threshold=90)
        vendor_name_match = name_matcher.match(name_of_vendor, extracted_data["name_of_vendor"])

        # Step 7: Build FLAT response
        response = {
            "name_of_vendor": extracted_data["name_of_vendor"],
            "corporate_identity_number": extracted_data["corporate_identity_number"],  
            "permanent_account_number": extracted_data["permanent_account_number"],  
            "date_of_incorporation": extracted_data["date_of_incorporation"],
            "match_code": match_code,  # 0=none, 1=cin, 2=pan, 3=both
            "name_of_vendor_match_score": vendor_name_match["score"]
        }
        
        return JSONResponse(content=response)
    
    except HTTPException as he:
        raise he
    except Exception as e:
        input_data = {"name_of_vendor": name_of_vendor, "corporate_identity_number": corporate_identity_number, "permanent_account_number": permanent_account_number, "document_provided": True}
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