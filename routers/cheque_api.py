from fastapi import File, UploadFile, Form, HTTPException, APIRouter, Header
from fastapi.responses import JSONResponse
from typing import Optional, Dict, List
import shutil
from pathlib import Path
import os
import tempfile
import re
from PIL import Image
import pytesseract
import PyPDF2
from pdf2image import convert_from_path
import numpy as np
from rapidfuzz import fuzz
import base64
from io import BytesIO
import easyocr
import cv2
from collections import Counter
from datetime import datetime
import logging
import torch
import platform
import gc
import logging
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from aiofiles import open as aio_open

#logger = logging.getLogger(__name__)

# Only set Tesseract path on Windows
if platform.system() == 'Windows':
    pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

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

failed_logger = logging.getLogger("cheque_failed_requests")
failed_logger.setLevel(logging.ERROR)

failed_handler = logging.FileHandler(
    os.path.join(log_dir, "cheque_logs.jsonl"),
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
            "account_number": input_data.get("account_number", "N/A"),
            "ifsc_code": input_data.get("ifsc_code", "N/A"),
            "document_provided": input_data.get("document_provided", False),
        },
        "exception": str(exception) if exception else None
    }
    failed_logger.error(json.dumps(log_message))

    for handler in failed_logger.handlers:
        handler.flush()
        
# cheque_router.py
router = APIRouter(
    prefix="/cheque_api",
    tags=["Cheque"]
)

# ==================== IMAGE PREPROCESSING ====================

class ImagePreprocessor:
    """Image preprocessing - Only used when needed"""

    @staticmethod
    def preprocess_for_ocr(image_path: str, output_dir: str) -> List[str]:
        """
        Create 3 preprocessed versions
        Returns list of preprocessed image paths
        """
        preprocessed_paths = []
        
        try:
            img = cv2.imread(image_path)
            if img is None:
                return [image_path]
            
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            
            # Run all 3 preprocessing in parallel
            with ThreadPoolExecutor(max_workers=3) as executor:
                # METHOD 1: Binary threshold (Otsu's) - high contrast text
                future_binary = executor.submit(
                    lambda: cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                )
                
                # METHOD 2: Adaptive threshold - fixes uneven lighting/shadow
                future_adaptive = executor.submit(
                    lambda: cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
                )
                
                # METHOD 3: Sharpened -  fixes blur
                future_sharp = executor.submit(
                    lambda: cv2.filter2D(gray, -1, np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]]))
                )
                
                _, binary = future_binary.result()
                adaptive = future_adaptive.result()
                sharpened = future_sharp.result()
            
            # Save all 3
            binary_path = os.path.join(output_dir, "binary.png")
            cv2.imwrite(binary_path, binary)
            preprocessed_paths.append(binary_path)
            
            adaptive_path = os.path.join(output_dir, "adaptive.png")
            cv2.imwrite(adaptive_path, adaptive)
            preprocessed_paths.append(adaptive_path)
            
            sharpened_path = os.path.join(output_dir, "sharpened.png")
            cv2.imwrite(sharpened_path, sharpened)
            preprocessed_paths.append(sharpened_path)
            
            return preprocessed_paths
            
        except Exception as e:
            return [image_path]
    
    @staticmethod
    # Increases resolution so small/blurred text becomes easier for OCR to read
    def upscale_image(image_path: str, scale_factor: int = 2) -> str:
        """Upscale image for better OCR"""
        try:
            img = cv2.imread(image_path)
            if img is None:
                return image_path
            
            height, width = img.shape[:2]
            new_dimensions = (width * scale_factor, height * scale_factor)
            upscaled = cv2.resize(img, new_dimensions, interpolation=cv2.INTER_CUBIC)
            
            upscaled_path = image_path.replace(".png", "_upscaled.png").replace(".jpg", "_upscaled.jpg")
            cv2.imwrite(upscaled_path, upscaled)
            return upscaled_path
        except Exception as e:
            return image_path


# ==================== TEXT CLEANER (FROM ORIGINAL CODE) ====================

class TextCleaner:
    """Clean OCR text for better regex matching"""
    
    @staticmethod
    def clean_account_number(text: str) -> str:
        """Fix common OCR errors in account numbers"""
        # Replace common misreads (EXACT FROM ORIGINAL)
        text = text.replace('O', '0').replace('o', '0')  # O -> 0 
        text = text.replace('I', '1').replace('l', '1')  # I/l -> 1
        text = text.replace('S', '5').replace('s', '5')  # S -> 5 (in numbers)
        return text
    
    @staticmethod
    def clean_ifsc(text: str) -> str:
        """Fix common OCR errors in IFSC codes"""
        text = text.replace('0', 'O')  # First 4 chars should be letters
        return text
    
    @staticmethod
    def fix_alc_to_ac(text: str) -> str:
        """Fix A/C misreads: A1C, AIC, alc -> A/C (EXACT FROM ORIGINAL)"""
        patterns = [
            (r'\bA1C\b', 'A/C'),
            (r'\bAIC\b', 'A/C'),
            (r'\balc\b', 'A/C'),
            (r'\bA IC\b', 'A/C'),
            (r'\bA lC\b', 'A/C'),
        ]
        for pattern, replacement in patterns:
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
        return text
    
    @staticmethod
    def merge_split_numbers(text: str) -> str:
        """
        Merge numbers split across lines
        Example: "ICI\n00\n1213" -> "ICI001213"
        """
        lines = text.split('\n')
        merged_lines = []
        i = 0
        
        while i < len(lines):
            current_line = lines[i].strip()
            
            if i + 1 < len(lines):
                next_line = lines[i + 1].strip()
                
                if (len(current_line) <= 15 and len(next_line) <= 15 and
                    current_line and next_line and
                    (current_line[-1].isalnum() and next_line[0].isalnum())):
                    
                    merged = current_line + next_line
                    merged_lines.append(merged)
                    i += 2
                    continue
            
            merged_lines.append(current_line)
            i += 1
        
        return '\n'.join(merged_lines)


# ==================== EASYOCR EXTRACTOR ====================

class EasyOCRExtractor:
    """Extract text using EasyOCR"""

    def __init__(self):
        # Auto-detect GPU availability
        gpu_available = torch.cuda.is_available()
        self.reader = easyocr.Reader(['en'], gpu=gpu_available)
        #print(f"EasyOCR ready! (GPU: {'Enabled' if gpu_available else 'Disabled'})")

    def _extract_from_pdf(self, pdf_path: str, temp_dir: Optional[str] = None) -> str:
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
                    # Save converted image to disk for reuse in Step 2 (avoids second conversion)
                    if temp_dir:
                        saved_image_path = os.path.join(temp_dir, "pdf_page.png")
                        images[0].save(saved_image_path, 'PNG')
                        #print(f"[PDF] Saved converted image for reuse: {saved_image_path}")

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
    
    def extract_text(self, file_path: str, temp_dir: Optional[str] = None) -> str:
        """Extract text from image or PDF"""
        
        # Check file extension
        file_ext = Path(file_path).suffix.lower()
        
        # If PDF, convert to image first
        if file_ext == '.pdf':
            return self._extract_from_pdf(file_path, temp_dir=temp_dir)
        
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
    
    def extract_from_single_image(self, image_path: str) -> str:
        """Extract text from a single image file"""
        try:
            img_array = cv2.imread(image_path)
            if img_array is not None:
                results = self.reader.readtext(img_array, detail=0)
                text = '\n'.join(results) if results else ""
                return text
        except Exception as e:
           raise Exception(f"EasyOCR failed on image: {str(e)}") 

    def extract_from_multiple_images(self, image_paths: List[str]) -> Dict[str, str]:
        """Extract text from multiple image files"""
        all_texts = {}
        
        with ThreadPoolExecutor(max_workers=3) as executor:
            future_to_path = {
                executor.submit(self.extract_from_single_image, path): f"easyocr_v{i}"
                for i, path in enumerate(image_paths)
            }
            for future in as_completed(future_to_path):
                source = future_to_path[future]
                try:
                    text = future.result()
                    if text.strip():
                        all_texts[source] = text
                except Exception as e:
                    pass
        
        return all_texts


# ==================== TESSERACT FALLBACK ====================

class TesseractIFSCFallback:
    """Tesseract fallback - ONLY for IFSC extraction"""
    
    @staticmethod
    def extract_ifsc_from_images(image_paths: List[str]) -> Optional[str]:
        """
        Run Tesseract on preprocessed images
        Extract ONLY IFSC code
        """

        ifsc_candidates = []
        
        # Only 2 best Tesseract configs
        tesseract_configs = [
            r'--oem 3 --psm 6',   # Uniform block
            r'--oem 3 --psm 11',  # Sparse text
        ]
             
        # Build all (image, config) combos for parallel execution
        combos = [(img_path, config) for img_path in image_paths for config in tesseract_configs]
        
        def run_tesseract(args):
            img_path, config = args
            try:
                # Add timeout of 10 seconds so it doesn't hang
                text = pytesseract.image_to_string(img_path, config=config, timeout=10)
                if text.strip():
                    # Merge split numbers
                    text = TextCleaner.merge_split_numbers(text)
                    return TesseractIFSCFallback._extract_ifsc_from_text(text)
            except Exception as e:
                pass
                # if "Timeout" in str(e):
                #     logger.warning(f"Tesseract timeout - skipping")
                # else:
                #     logger.error(f"Tesseract error: {e}")
            return None
        
        # Parallel execution - Tesseract spawns separate processes, no GIL issue
        with ThreadPoolExecutor(max_workers=min(4, len(combos))) as executor:
            results = list(executor.map(run_tesseract, combos))
        
        # Collect valid candidates
        ifsc_candidates = [r for r in results if r is not None]
        
        # Return most common IFSC
        if ifsc_candidates:
            counter = Counter(ifsc_candidates)
            most_common_ifsc = counter.most_common(1)[0][0]
            return most_common_ifsc
        
        return None
    
    @staticmethod
    def _extract_ifsc_from_text(text: str) -> Optional[str]:
        """Extract IFSC code from text"""
        text_upper = text.upper()
        
        # IFSC patterns (EXACT FROM ORIGINAL)
        ifsc_pattern = r'(?<![A-Z0-9])[A-Z]{4}[O0][A-Z0-9O]{6}(?![A-Z0-9])' 
        ifsc_match = re.search(ifsc_pattern, text_upper)
        
        if ifsc_match:
            ifsc_code = ifsc_match.group(0)
            # Replace ALL 'O' with '0' (OCR mistake correction)
            ifsc_code = ifsc_code.replace('O', '0')
            if len(ifsc_code) == 11:
                return ifsc_code
        
        return None


# ==================== CHEQUE EXTRACTOR (EXACT FROM ORIGINAL) ====================

class ChequeExtractor:
    """Extract cheque data using regex - EXACT FROM ORIGINAL CODE"""
    
    @staticmethod
    def extract(text: str) -> Dict:
        """Extract cheque data (EXACT FROM ORIGINAL)"""
        data = {
            "ifsc_code": None,
            "account_number": None,
            "name": None
        }
        
        # Clean text for A/C patterns
        text = TextCleaner.fix_alc_to_ac(text)
        text_upper = text.upper()
        
        # Extract IFSC Code - EXACT FROM ORIGINAL
        # IFSC format: 4 letters + 0 (always) + 6 alphanumeric = 11 chars total
        # OCR reads digit '0' as letter 'O', so we replace all O with 0
        
        # Pattern: 4 letters + anything that looks like IFSC (11 chars total)
        ifsc_pattern = r'(?<![A-Z0-9])[A-Z]{4}[O0][A-Z0-9O]{6}(?![A-Z0-9])' #r'\b([A-Z]{4}[O0][A-Z0-9O]{6})\b'
        ifsc_match = re.search(ifsc_pattern, text_upper)
        
        if ifsc_match:
            ifsc_code = ifsc_match.group(0)
            # Replace ALL 'O' with '0' (OCR mistake correction)
            ifsc_code = ifsc_code.replace('O', '0')
            if len(ifsc_code) == 11:
                data["ifsc_code"] = ifsc_code
        
        # Extract Account Number with cleaning - EXACT FROM ORIGINAL
        cleaned_text = TextCleaner.clean_account_number(text_upper)
        
        ac_patterns = [
            r'A/?C\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'ACCOUNT\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'(?:A/C|ACCOUNT)\s+(\d{9,18})',
            r'(?:NUMBER|NO\.?)\s*:?\s*(\d{11,18})',
            # Look for long digit sequences
            r'\b(\d{11,18})\b'
        ]
        
        for pattern in ac_patterns:
            ac_match = re.search(pattern, cleaned_text)
            if ac_match:
                account_num = ac_match.group(1)
                # CRITICAL: Original code uses >= 10 (not >= 9)
                if len(account_num) >= 10:
                    data["account_number"] = account_num
                    break
        
        # Extract Name - EXACT FROM ORIGINAL
        name_patterns = [
            # Pattern 1: PAY TO THE ORDER OF [NAME] OR BEARER
            r'PAY\s+TO\s+THE\s+ORDER\s+OF\s+([A-Z][A-Z\s\.]{2,50}?)(?:\s+OR\s+BEARER|\s+ORBEARER|\s+OR|\s+BEARER)',
            # Pattern 2: PAY [NAME] OR BEARER
            r'PAY\s+([A-Z][A-Z\s\.]{2,50}?)(?:\s+OR\s+BEARER|\s+ORBEARER|\s+OR|\s+BEARER)',
            # Pattern 3: Just after PAY, before RUPEES/RS
            r'PAY\s+([A-Z][A-Z\s\.]{3,50}?)(?:\s+RUPEES|\s+RS\.|\s+RS\s)',
            # Pattern 4: PAYEE: [NAME]
            r'(?:PAY|PAYEE)\s*:?\s*([A-Z][A-Z\s\.]{3,40}?)(?:\s+OR|\s*\n|\s+RS)',
            # Pattern 5: NAME on line before "Or Bearer" (handles multiline cheques)
            r'([A-Z][A-Z\s\.]{2,50}?)\s*\n[^\n]*(?:Or\s+Bearer|OR\s+BEARER)',
        ] 

        # Blacklist of invalid names
        invalid_names = [
            'OR ORDER', 'ORDER', 'OR BEARER', 'BEARER', 'ORBEARER', 
            'RUPEES', 'RS', 'OR', 'THE ORDER OF', 'PAY', 'ACCOUNT', 'IFSC'
        ]

        invalid_keywords = [
            'BANK', 'BRANCH', 'LIMITED', 'LTD', 'PRIVATE', 'PVT', 'BRANCH CODE',
            'MICR', 'IFSC', 'ACCOUNT', 'RUPEES', 'RS.', 'AMOUNT', 'DATE', 'ABLE'
        ]

        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                
                # Clean up name
                name = re.sub(r'\s+', ' ', name)
                
                # Remove trailing unwanted patterns
                name = re.sub(r'\s+(?:AT\s+)?(?:PAR|AL|IDBI|AXIS|ACMEBANK|HDFC|SBI|PNB|BOB|IOB|ORIENTAL|KARNATAKA|CANARA).*$', '', name).strip()
                
                # Split on common delimiters and take first meaningful part
                # This handles cases like "NAME AT PAR AL ALI IDBI BANK"
                parts = re.split(r'\s+(?:AT|AL|ALSO|KNOWN|AND)\s+', name)
                name = parts[0].strip()
                
                # Remove any remaining garbage after spaces + uppercase keywords
                for keyword in invalid_keywords:
                    name = re.sub(rf'\s+{keyword}.*$', '', name, flags=re.IGNORECASE).strip()
                
                # Validate name
                if (len(name) > 2 and 
                    not name.isdigit() and 
                    name not in invalid_names and
                    not any(invalid in name for invalid in invalid_names)):
                    
                    # Final check: name shouldn't be mostly bank/branch references
                    keyword_count = sum(1 for kw in invalid_keywords if kw in name)
                    if keyword_count == 0:
                        data["name"] = name
                        break

        return data


# ==================== MAIN EXTRACTION ORCHESTRATOR ====================

class CascadingChequeExtractor:
    """
    Cascading extraction strategy:
    1. Plain EasyOCR → Extract all fields
    2. If account OR ifsc empty → Preprocessed EasyOCR → Extract missing fields only
    3. If ifsc still empty → Tesseract → Extract IFSC only
    """
    
    def __init__(self):
        self.easyocr = get_easyocr_extractor()  # Use shared instance
    
    def extract(self, file_path: str, temp_dir: str, plain_text: Optional[str] = None) -> Dict:
        """Main extraction with cascading logic"""
        
        # Result container
        extracted = {
            "ifsc_code": None,
            "account_number": None,
            "name": None
        }
        
        # STEP 1: Plain EasyOCR (no preprocessing) - USE ORIGINAL METHOD
        #print("\n📍 STEP 1: Plain EasyOCR extraction...")         
        
        # If plain_text not provided, extract it
        if plain_text is None:
            plain_text = self.easyocr.extract_text(file_path)
           
        # Use ORIGINAL extract method
        extracted = ChequeExtractor.extract(plain_text)
        
        # STEP 2: Check if preprocessing needed
        needs_preprocessing = (not extracted["ifsc_code"] or not extracted["account_number"])
        
        if needs_preprocessing:
            #print("\n📍 STEP 2: Account or IFSC empty - Running preprocessed EasyOCR...")  
            
            # Determine file type
            file_ext = Path(file_path).suffix.lower()

            # Get the image path (convert PDF if needed)
            if file_ext == '.pdf':
                # Reuse already-converted image from Step 1 if it exists
                reused_path = os.path.join(temp_dir, "pdf_page.png")
                if os.path.exists(reused_path):
                    #print("[REUSE] Using already-converted PDF image from Step 1")
                    image_path = reused_path
                else:
                    # Fallback: convert again only if Step 1 didn't save it
                    try:
                        images = convert_from_path(file_path, first_page=1, last_page=1, dpi=300)
                        if images:
                            image_path = reused_path
                            images[0].save(image_path, 'PNG')
                            images[0].close()
                        else:
                            image_path = file_path
                    except Exception as e:
                        image_path = file_path
            else:
                image_path = file_path
            
            # Upscale
            upscaled_path = ImagePreprocessor.upscale_image(image_path, scale_factor=2)
            
            # Preprocess
            preprocessed_paths = ImagePreprocessor.preprocess_for_ocr(upscaled_path, temp_dir)
            
            # Extract from preprocessed versions
            preprocessed_texts = self.easyocr.extract_from_multiple_images(preprocessed_paths)

            # Collect ALL candidates from all preprocessed versions
            ifsc_candidates = []
            account_candidates = []

            for source, text in preprocessed_texts.items():
                # Merge split numbers first
                text = TextCleaner.merge_split_numbers(text)
                
                # Extract using original method
                temp_data = ChequeExtractor.extract(text)
                
                # Collect candidates instead of taking first found
                if temp_data["ifsc_code"]:
                    ifsc_candidates.append(temp_data["ifsc_code"])
                    #print(f"[DEBUG] {source} IFSC candidate: {temp_data['ifsc_code']}")
                
                if temp_data["account_number"]:
                    account_candidates.append(temp_data["account_number"])
                    #print(f"[DEBUG] {source} Account candidate: {temp_data['account_number']}")

            # Pick by majority vote (same logic as TesseractIFSCFallback)
            if not extracted["ifsc_code"] and ifsc_candidates:
                extracted["ifsc_code"] = Counter(ifsc_candidates).most_common(1)[0][0]
                #print(f"[DEBUG] Voted IFSC: {extracted['ifsc_code']} from {ifsc_candidates}")

            if not extracted["account_number"] and account_candidates:
                extracted["account_number"] = Counter(account_candidates).most_common(1)[0][0]
                #print(f"[DEBUG] Voted Account: {extracted['account_number']} from {account_candidates}")
            
            # STEP 3: Tesseract fallback for IFSC only
            if not extracted["ifsc_code"]:
                #print("\n📍 STEP 3: IFSC still empty - Tesseract fallback...")   
                tesseract_ifsc = TesseractIFSCFallback.extract_ifsc_from_images(preprocessed_paths)
                if tesseract_ifsc:
                    extracted["ifsc_code"] = tesseract_ifsc
        else:
            #logger.info("All fields extracted from plain EasyOCR - no preprocessing needed")
            pass
        
        return extracted

# Module level - initialize once
cascading_extractor = None

def get_cascading_extractor():
    global cascading_extractor
    if cascading_extractor is None:
        cascading_extractor = CascadingChequeExtractor()
    return cascading_extractor

# ==================== NAME MATCHER (EXACT FROM ORIGINAL) ====================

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

        # Debug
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


# ==================== HELPER FUNCTIONS (EXACT FROM ORIGINAL) ====================

def normalize_account_number(acc_num: str) -> str:
    """Normalize account number by removing spaces, dashes, and converting to uppercase"""
    if not acc_num:
        return ""
    # Remove spaces, dashes
    return re.sub(r'[\s\-]', '', acc_num)


def normalize_ifsc_code(ifsc: str) -> str:
    """Normalize IFSC code by removing spaces, dashes, and converting to uppercase"""
    if not ifsc:
        return ""
    # Remove spaces, dashes, and convert to uppercase
    return re.sub(r'[\s\-]', '', ifsc.upper())


def calculate_match_code(input_acc: str, extracted_acc: str, input_ifsc: str, extracted_ifsc: str) -> int:
    """
    Calculate match code based on account and IFSC matching
    
    Returns:
        0: Both not matching
        1: Only account matching
        2: Only IFSC matching
        3: Both matching
    """
    # Normalize
    norm_input_acc = normalize_account_number(input_acc)
    norm_extracted_acc = normalize_account_number(extracted_acc)
    norm_input_ifsc = normalize_ifsc_code(input_ifsc)
    norm_extracted_ifsc = normalize_ifsc_code(extracted_ifsc)
    
    # Compare
    account_match = norm_input_acc == norm_extracted_acc
    ifsc_match = norm_input_ifsc == norm_extracted_ifsc
    
    # Calculate code
    if account_match and ifsc_match:
        return 3  # Both matching
    elif account_match and not ifsc_match:
        return 1  # Only account matching
    elif not account_match and ifsc_match:
        return 2  # Only IFSC matching
    else:
        return 0  # Both not matching


# ==================== CHEQUE API ENDPOINT ROUTER ====================

@router.post("/process")
async def process_cheque_document(
    document_base64: Optional[str] = Form(None),  # For both images AND PDFs as base64
    document: Optional[UploadFile] = File(None),  # For both PDF and Image file uploads
    name: str = Form(...),
    account_number: str = Form(...),
    ifsc_code: str = Form(...),
    customer_id: Optional[str] = Header(None),
):
    """
    Process Cheque and extract data with matching
    
    Args:
        document_base64: Base64 encoded file (PDF or Image: JPG, PNG, TIFF, BMP). 
                         Provide either this OR 'document' file upload, not both.
        document: File upload (PDF or Image: JPG, PNG, TIFF, BMP). 
                  Provide either this OR 'document_base64', not both.
        name: Payee name to match (required)
        account_number: Account number to match (required)
        ifsc_code: IFSC code to match (required)
        customer_id: Customer ID from headers (optional)
    
    Returns:
        JSON with extraction, account_match, ifsc_match, and name_matching
    """
       
    # Step 1: Validate that exactly one input is provided
    if not document_base64 and not document:
        input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": False}
        log_failed_request("Either 'document_base64' or 'document' file upload must be provided", input_data, customer_id, "VALIDATION_ERROR")
        raise HTTPException(
            status_code=400,
            detail="Either 'document_base64' or 'document' file upload must be provided"
        )
    
    if document_base64 and document:
        input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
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
                input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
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
                    input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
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
                input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
                log_failed_request(f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP", input_data, customer_id, "VALIDATION_ERROR")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid file type '{file_ext}'. Supported formats: PDF, JPG, JPEG, PNG, TIFF, BMP"
                )
            
            # Save uploaded file to temp location
            temp_file_path = os.path.join(temp_dir, document.filename)
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(document.file, buffer)             
        
        # Step 3: CASCADING EXTRACTION
        extractor = get_cascading_extractor()

        # Extract text once using extractor's EasyOCR instance
        try:
            plain_text = extractor.easyocr.extract_text(temp_file_path, temp_dir=temp_dir)
        except Exception as e:
            input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
            log_failed_request(f"Text extraction failed: {str(e)}", input_data, customer_id, "PROCESSING_ERROR", e)
            raise HTTPException(
                status_code=500,
                detail="Failed to extract text from document. The document may be corrupted, encrypted, or EasyOCR/Poppler is not properly configured."
            )
        
        # Check text extraction
        if not plain_text or len(plain_text.strip()) < 20:
            input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
            log_failed_request("Unable to extract sufficient text from document", input_data, customer_id, "PROCESSING_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Unable to extract sufficient text from document"
            )
        
        # Detect if it's a valid cheque
        text_lower = plain_text.lower()
        
        is_cheque = False
        cheque_keywords = ['pay', 'pay to', 'rupees', 'rupees only', 'rs', 'account', 'ifsc', 
                           'micr', 'cheque', 'bank']
        
        # Find which keywords matched (with word boundaries)
        matched_keywords = []
        for keyword in cheque_keywords:
            # Use regex word boundary for single words, substring match for phrases
            if ' ' in keyword:
                # Multi-word phrase - exact substring match
                if keyword in text_lower:
                    matched_keywords.append(keyword)
            else:
                # Single word - use word boundary to avoid partial matches
                pattern = r'\b' + re.escape(keyword) + r'\b'
                if re.search(pattern, text_lower):
                    matched_keywords.append(keyword)

        # Check for at least 2 cheque keywords
        keyword_count = len(matched_keywords)
        # DEBUG 1: Show which keywords matched
        #print(f"Cheque Keywords Found: {matched_keywords}")

        if keyword_count >= 2:
            is_cheque = True
        
        if not is_cheque:
            input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
            log_failed_request("Not a valid Cheque", input_data, customer_id, "VALIDATION_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Not a valid Cheque"
            )
        
        # Run extraction (reuse plain_text - no re-extraction)
        extracted_data = extractor.extract(temp_file_path, temp_dir, plain_text=plain_text)

        # If critical fields not found, treat as invalid cheque
        if not extracted_data.get("account_number"):
            input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
            log_failed_request("Not a valid Cheque document", input_data, customer_id, "VALIDATION_ERROR")
            raise HTTPException(
                status_code=400,
                detail="Not a valid Cheque document"
            )

        # Step 4: Calculate match code (0-3)
        match_code = calculate_match_code(
            account_number,
            extracted_data["account_number"] if extracted_data["account_number"] else "",
            ifsc_code,
            extracted_data["ifsc_code"] if extracted_data["ifsc_code"] else ""
        )

        # Step 5: Name matching using fuzzy logic (now required)
        name_matcher = NameMatcher(threshold=90)
        name_match = name_matcher.match(name, extracted_data["name"])

        # Step 6: Build FLAT response
        response = {
            "ifsc_code": extracted_data["ifsc_code"],
            "account_number": extracted_data["account_number"],
            "name": extracted_data["name"],
            "match_code": match_code,   # 0=none, 1=acc, 2=ifsc, 3=both
            "name_match_score": name_match["score"]  
        }
            
        return JSONResponse(content=response)
    
    except HTTPException as he:
        raise he
    except Exception as e:
        input_data = {"name": name, "account_number": account_number, "ifsc_code": ifsc_code, "document_provided": True}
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
    uvicorn.run(router, host="0.0.0.0", port=8000)