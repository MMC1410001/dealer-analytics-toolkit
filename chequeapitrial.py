#################### includes all config and preprocessing that possibly can give IFSC CODE
####################
from fastapi import FastAPI, File, UploadFile, Form, HTTPException, APIRouter
from fastapi.responses import JSONResponse
from typing import Optional, Dict, List, Tuple
import shutil
from pathlib import Path
import os
import tempfile
import re
import json
import PyPDF2
from PIL import Image, ImageEnhance, ImageFilter
import pytesseract
from pdf2image import convert_from_path
from datetime import datetime
import numpy as np
from rapidfuzz import fuzz
import base64
from io import BytesIO
import easyocr
import cv2
from abbreviations import ABBREVIATION_MAP

pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

router = APIRouter(
    prefix="/cheque_api",
    tags=["Cheque"]
)

# ==================== NEW: IMAGE PREPROCESSING ====================

class ImagePreprocessor:
    """Advanced image preprocessing for better OCR results"""
    
    @staticmethod
    def preprocess_for_ocr(image_path: str, output_dir: str) -> List[str]:
        """
        Create multiple preprocessed versions of the image for OCR
        Returns list of preprocessed image paths
        """
        preprocessed_paths = []
        
        try:
            # Read image
            img = cv2.imread(image_path)
            if img is None:
                return [image_path]
            
            # 1. High contrast grayscale
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            contrast_path = os.path.join(output_dir, "contrast.png")
            cv2.imwrite(contrast_path, gray)
            preprocessed_paths.append(contrast_path)
            
            # 2. Binary threshold (Otsu's method)
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            binary_path = os.path.join(output_dir, "binary.png")
            cv2.imwrite(binary_path, binary)
            preprocessed_paths.append(binary_path)
            
            # 3. Adaptive threshold (better for uneven lighting)
            adaptive = cv2.adaptiveThreshold(
                gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                cv2.THRESH_BINARY, 11, 2
            )
            adaptive_path = os.path.join(output_dir, "adaptive.png")
            cv2.imwrite(adaptive_path, adaptive)
            preprocessed_paths.append(adaptive_path)
            
            # 4. Denoised version
            denoised = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
            denoised_path = os.path.join(output_dir, "denoised.png")
            cv2.imwrite(denoised_path, denoised)
            preprocessed_paths.append(denoised_path)
            
            # 5. Sharpened version
            kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
            sharpened = cv2.filter2D(gray, -1, kernel)
            sharpened_path = os.path.join(output_dir, "sharpened.png")
            cv2.imwrite(sharpened_path, sharpened)
            preprocessed_paths.append(sharpened_path)
            
            # 6. Dilated (thicken text)
            kernel = np.ones((2,2), np.uint8)
            dilated = cv2.dilate(binary, kernel, iterations=1)
            dilated_path = os.path.join(output_dir, "dilated.png")
            cv2.imwrite(dilated_path, dilated)
            preprocessed_paths.append(dilated_path)
            
            print(f"✅ Created {len(preprocessed_paths)} preprocessed versions")
            return preprocessed_paths
            
        except Exception as e:
            print(f"⚠️ Preprocessing error: {e}")
            return [image_path]
    
    @staticmethod
    def upscale_image(image_path: str, scale_factor: int = 2) -> str:
        """Upscale image for better OCR (especially for small text)"""
        try:
            img = cv2.imread(image_path)
            if img is None:
                return image_path
            
            # Upscale
            height, width = img.shape[:2]
            new_dimensions = (width * scale_factor, height * scale_factor)
            upscaled = cv2.resize(img, new_dimensions, interpolation=cv2.INTER_CUBIC)
            
            # Save
            upscaled_path = image_path.replace(".png", "_upscaled.png")
            cv2.imwrite(upscaled_path, upscaled)
            return upscaled_path
        except Exception as e:
            print(f"⚠️ Upscaling error: {e}")
            return image_path


# ==================== IMPROVED OCR EXTRACTORS ====================

class MultiOCRExtractor:
    """Extract text using MULTIPLE OCR engines and preprocessing strategies"""
    
    def __init__(self):
        print("🔄 Initializing MultiOCR (EasyOCR + Tesseract)...")
        self.easyocr_reader = easyocr.Reader(['en'], gpu=False)
        print("✅ MultiOCR ready!")
    
    def _extract_from_pdf(self, pdf_path: str, temp_dir: str) -> Dict[str, str]:
        """Extract text from PDF using multiple strategies"""
        all_texts = {}
        
        try:
            # Convert PDF to high-res image
            images = convert_from_path(pdf_path, first_page=1, last_page=1, dpi=300)
            
            if not images:
                return all_texts
            
            # Save as temporary image
            temp_image_path = os.path.join(temp_dir, "pdf_page.png")
            images[0].save(temp_image_path, 'PNG')
            images[0].close()
            
            # Extract from this image
            all_texts = self._extract_from_image(temp_image_path, temp_dir)
            
            return all_texts
            
        except Exception as e:
            print(f"⚠️ PDF extraction error: {e}")
            return all_texts
    
    def _extract_from_image(self, image_path: str, temp_dir: str) -> Dict[str, str]:
        """Extract text from image using multiple preprocessing + OCR combinations"""
        all_texts = {}
        
        # Step 1: Upscale image first
        upscaled_path = ImagePreprocessor.upscale_image(image_path, scale_factor=2)
        
        # Step 2: Create preprocessed versions
        preprocessed_images = ImagePreprocessor.preprocess_for_ocr(upscaled_path, temp_dir)
        
        # Step 3: Run BOTH OCR engines on each preprocessed version
        for i, img_path in enumerate(preprocessed_images):
            # EasyOCR
            try:
                img_array = cv2.imread(img_path)
                if img_array is not None:
                    results = self.easyocr_reader.readtext(img_array, detail=0)
                    text = '\n'.join(results) if results else ""
                    if text.strip():
                        all_texts[f"easyocr_v{i}"] = text
            except Exception as e:
                print(f"⚠️ EasyOCR error on version {i}: {e}")
            
            # Tesseract with multiple configs
            tesseract_configs = [
                r'--oem 3 --psm 6',   # Uniform block
                r'--oem 3 --psm 11',  # Sparse text
                r'--oem 3 --psm 3',   # Auto
                r'--oem 1 --psm 6',   # LSTM only
            ]
            
            for j, config in enumerate(tesseract_configs):
                try:
                    text = pytesseract.image_to_string(img_path, config=config)
                    if text.strip():
                        all_texts[f"tesseract_v{i}_cfg{j}"] = text
                except Exception as e:
                    print(f"⚠️ Tesseract error v{i} cfg{j}: {e}")
        
        return all_texts
    
    def extract_all_texts(self, file_path: str, temp_dir: str) -> Dict[str, str]:
        """Main extraction method - returns all OCR results"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            return self._extract_from_pdf(file_path, temp_dir)
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            return self._extract_from_image(file_path, temp_dir)
        else:
            return {}


# ==================== IMPROVED TEXT CLEANER ====================

class TextCleaner:
    """Clean OCR text for better regex matching"""
    
    @staticmethod
    def clean_account_number(text: str) -> str:
        """Fix common OCR errors in account numbers"""
        text = text.replace('O', '0').replace('o', '0')
        text = text.replace('I', '1').replace('l', '1')
        text = text.replace('S', '5').replace('s', '5')
        text = text.replace('Z', '2').replace('z', '2')
        return text
    
    @staticmethod
    def clean_ifsc(text: str) -> str:
        """Fix common OCR errors in IFSC codes"""
        # IFSC format: 4 letters + 1 zero + 6 alphanumeric
        # Common issues: 0 read as O, I read as 1, etc.
        return text
    
    @staticmethod
    def fix_alc_to_ac(text: str) -> str:
        """Fix A/C misreads"""
        patterns = [
            (r'\bA1C\b', 'A/C'), (r'\bAIC\b', 'A/C'), (r'\balc\b', 'A/C'),
            (r'\bA IC\b', 'A/C'), (r'\bA lC\b', 'A/C'),
        ]
        for pattern, replacement in patterns:
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
        return text
    
    @staticmethod
    def merge_split_numbers(text: str) -> str:
        """
        Merge numbers that are split across lines (CRITICAL for IFSC/Account Number)
        Example: "ICI\n00\n1213" -> "ICI001213"
        """
        lines = text.split('\n')
        merged_lines = []
        i = 0
        
        while i < len(lines):
            current_line = lines[i].strip()
            
            # Look ahead for potential continuations
            if i + 1 < len(lines):
                next_line = lines[i + 1].strip()
                
                # If current line ends with letters/digits and next starts with digits
                # AND both are short (likely split IFSC or account number)
                if (len(current_line) <= 15 and len(next_line) <= 15 and
                    current_line and next_line and
                    (current_line[-1].isalnum() and next_line[0].isalnum())):
                    
                    # Merge them
                    merged = current_line + next_line
                    merged_lines.append(merged)
                    i += 2
                    continue
            
            merged_lines.append(current_line)
            i += 1
        
        return '\n'.join(merged_lines)


# ==================== IMPROVED CHEQUE EXTRACTOR ====================

class ImprovedChequeExtractor:
    """Extract cheque data using MULTIPLE text sources with intelligent merging"""
    
    @staticmethod
    def extract_ifsc_from_text(text: str) -> Optional[str]:
        """Extract IFSC code with better pattern matching"""
        # Clean and merge split numbers
        text = TextCleaner.merge_split_numbers(text)
        text_upper = text.upper()
        
        # IFSC patterns (more flexible)
        patterns = [
            # Standard: 4 letters + 0 + 6 alphanumeric
            r'\b([A-Z]{4}[O0][A-Z0-9O]{6})\b',
            # With spaces/dashes
            r'\b([A-Z]{4}[\s\-]?[O0][\s\-]?[A-Z0-9O]{6})\b',
            # Labeled
            r'IFSC[\s:]*([A-Z]{4}[O0][A-Z0-9O]{6})',
            r'CODE[\s:]*([A-Z]{4}[O0][A-Z0-9O]{6})',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text_upper)
            if match:
                ifsc = match.group(1)
                # Clean: remove spaces/dashes
                ifsc = re.sub(r'[\s\-]', '', ifsc)
                # Fix: Replace ALL O with 0 (OCR mistake)
                ifsc = ifsc.replace('O', '0')
                
                # Validate length
                if len(ifsc) == 11:
                    return ifsc
        
        return None
    
    @staticmethod
    def extract_account_number_from_text(text: str) -> Optional[str]:
        """Extract account number with better pattern matching"""
        # Clean and merge
        text = TextCleaner.merge_split_numbers(text)
        text = TextCleaner.fix_alc_to_ac(text)
        text_upper = text.upper()
        cleaned = TextCleaner.clean_account_number(text_upper)
        
        patterns = [
            r'A/?C\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'ACCOUNT\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'(?:A/C|ACCOUNT)\s+(\d{9,18})',
            r'(?:NUMBER|NO\.?)\s*:?\s*(\d{11,18})',
            # Flexible: just long digit sequences
            r'\b(\d{11,18})\b',
            r'\b(\d{9,10})\b',  # Sometimes 9-10 digits
        ]
        
        for pattern in patterns:
            match = re.search(pattern, cleaned)
            if match:
                acc_num = match.group(1)
                if len(acc_num) >= 9:
                    return acc_num
        
        return None
    
    @staticmethod
    def extract_name_from_text(text: str) -> Optional[str]:
        """Extract payee name"""
        text_upper = text.upper()
        
        name_patterns = [
            r'PAY\s+TO\s+THE\s+ORDER\s+OF\s+([A-Z][A-Z\s\.]{2,50}?)(?:\s+OR\s+BEARER|\s+ORBEARER|\s+OR|\s+BEARER)',
            r'PAY\s+([A-Z][A-Z\s\.]{2,50}?)(?:\s+OR\s+BEARER|\s+ORBEARER|\s+OR|\s+BEARER)',
            r'PAY\s+([A-Z][A-Z\s\.]{3,50}?)(?:\s+RUPEES|\s+RS\.|\s+RS\s)',
            r'(?:PAY|PAYEE)\s*:?\s*([A-Z][A-Z\s\.]{3,40}?)(?:\s+OR|\s*\n|\s+RS)',
        ]
        
        invalid_names = [
            'OR ORDER', 'ORDER', 'OR BEARER', 'BEARER', 'ORBEARER',
            'RUPEES', 'RS', 'OR', 'THE ORDER OF'
        ]
        
        for pattern in name_patterns:
            match = re.search(pattern, text_upper)
            if match:
                name = match.group(1).strip()
                name = re.sub(r'\s+', ' ', name)
                name = re.sub(r'ORBEARER.*', '', name).strip()
                name = re.sub(r'OR\s+BEARER.*', '', name).strip()
                name = re.sub(r'RUPEES.*', '', name).strip()
                
                if (len(name) > 2 and not name.isdigit() and
                    name not in invalid_names and
                    not any(inv in name for inv in invalid_names)):
                    return name
        
        return None
    
    @staticmethod
    def extract_from_multiple_sources(all_texts: Dict[str, str]) -> Dict:
        """
        Extract cheque data from MULTIPLE OCR results
        Use voting/confidence mechanism
        """
        ifsc_candidates = []
        account_candidates = []
        name_candidates = []
        
        # Extract from each text source
        for source_name, text in all_texts.items():
            if not text or len(text.strip()) < 5:
                continue
            
            # Extract IFSC
            ifsc = ImprovedChequeExtractor.extract_ifsc_from_text(text)
            if ifsc:
                ifsc_candidates.append(ifsc)
                print(f"✅ {source_name} found IFSC: {ifsc}")
            
            # Extract Account Number
            acc_num = ImprovedChequeExtractor.extract_account_number_from_text(text)
            if acc_num:
                account_candidates.append(acc_num)
                print(f"✅ {source_name} found Account: {acc_num}")
            
            # Extract Name
            name = ImprovedChequeExtractor.extract_name_from_text(text)
            if name:
                name_candidates.append(name)
                print(f"✅ {source_name} found Name: {name}")
        
        # VOTING: Pick most common result
        def pick_most_common(candidates: List[str]) -> Optional[str]:
            if not candidates:
                return None
            # Count occurrences
            from collections import Counter
            counter = Counter(candidates)
            # Return most common
            most_common = counter.most_common(1)[0][0]
            return most_common
        
        return {
            "ifsc_code": pick_most_common(ifsc_candidates),
            "account_number": pick_most_common(account_candidates),
            "name": pick_most_common(name_candidates)
        }


# ==================== KEEP YOUR EXISTING CLASSES ====================

class NameMatcher:
    """Fuzzy matching for business names"""

    def __init__(self, threshold: int = 90):
        self.threshold = threshold

    def expand_abbreviations(self, name: str) -> str:
        if not name:
            return ""
        tokens = name.split()
        expanded_tokens = []
        for token in tokens:
            if token in ABBREVIATION_MAP:
                expanded_tokens.append(ABBREVIATION_MAP[token])
            else:
                expanded_tokens.append(token)
        return ' '.join(expanded_tokens)

    def normalize_name(self, name: str) -> str:
        if not name:
            return ""
        name = name.lower().strip()
        name = re.sub(r'^m/s\.?\s*', '', name)
        name = self.expand_abbreviations(name)
        name = re.sub(r'[^\w\s]', ' ', name)
        name = ' '.join(name.split())
        return name.strip()

    def calculate_similarity(self, name1: str, name2: str) -> float:
        norm1 = self.normalize_name(name1)
        norm2 = self.normalize_name(name2)
        simple_ratio = fuzz.ratio(norm1, norm2)
        token_sort_ratio = fuzz.token_sort_ratio(norm1, norm2)
        weighted_average = (simple_ratio * 0.70 + token_sort_ratio * 0.30)
        return weighted_average
    
    def match(self, input_name: str, extracted_name: str) -> Dict:
        if not input_name or not extracted_name or extracted_name is None:
            return {"matched": False, "score": None}
        score = self.calculate_similarity(input_name, extracted_name)
        is_match = score >= self.threshold
        return {"matched": is_match, "score": round(score, 1)}


def normalize_account_number(acc_num: str) -> str:
    if not acc_num:
        return ""
    return re.sub(r'[\s\-]', '', acc_num)

def normalize_ifsc_code(ifsc: str) -> str:
    if not ifsc:
        return ""
    return re.sub(r'[\s\-]', '', ifsc.upper())

def compare_account_numbers(input_acc: str, extracted_acc: str) -> bool:
    norm_input = normalize_account_number(input_acc)
    norm_extracted = normalize_account_number(extracted_acc)
    return norm_input == norm_extracted

def compare_ifsc_codes(input_ifsc: str, extracted_ifsc: str) -> bool:
    norm_input = normalize_ifsc_code(input_ifsc)
    norm_extracted = normalize_ifsc_code(extracted_ifsc)
    return norm_input == norm_extracted


# ==================== IMPROVED API ENDPOINT ====================

@router.post("/process")
async def process_cheque_document(
    document_base64: Optional[str] = Form(None),
    document: Optional[UploadFile] = File(None),
    document_number: int = Form(...),
    name: Optional[str] = Form(None),
    account_number: str = Form(...),
    ifsc_code: str = Form(...)
):
    """Process Cheque with ADVANCED multi-OCR extraction"""
    
    if document_number != 5:
        raise HTTPException(status_code=400, detail="Invalid document_number. Must be 5 for Cheque.")
    
    if not document_base64 and not document:
        raise HTTPException(status_code=400, detail="Either document_base64 or document must be provided")
    
    if document_base64 and document:
        raise HTTPException(status_code=400, detail="Provide either document_base64 OR document, not both")
    
    temp_dir = tempfile.mkdtemp()
    temp_file_path = None
    
    try:
        # Handle input
        if document_base64:
            if ',' in document_base64:
                document_base64 = document_base64.split(',')[1]
            file_bytes = base64.b64decode(document_base64, validate=True)
            
            # Detect file type
            file_ext = None
            if file_bytes.startswith(b'\xff\xd8\xff'):
                file_ext = '.jpg'
            elif file_bytes.startswith(b'\x89PNG'):
                file_ext = '.png'
            else:
                img = Image.open(BytesIO(file_bytes))
                file_ext = f'.{img.format.lower()}'
                img.close()
            
            temp_file_path = os.path.join(temp_dir, f"document{file_ext}")
            with open(temp_file_path, "wb") as f:
                f.write(file_bytes)
        else:
            file_ext = Path(document.filename).suffix.lower()
            if file_ext != '.pdf':
                raise HTTPException(status_code=400, detail="Invalid file type. PDF only for uploads.")
            temp_file_path = os.path.join(temp_dir, document.filename)
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(document.file, buffer)
        
        # STEP 1: Extract using MultiOCR (creates multiple versions)
        print("\n🔍 Starting MULTI-OCR extraction...")
        multi_ocr = MultiOCRExtractor()
        all_texts = multi_ocr.extract_all_texts(temp_file_path, temp_dir)
        
        if not all_texts:
            raise HTTPException(status_code=400, detail="Unable to extract text from document")
        
        print(f"✅ Extracted {len(all_texts)} text versions")
        
        # STEP 2: Extract cheque data from ALL sources with voting
        extracted_data = ImprovedChequeExtractor.extract_from_multiple_sources(all_texts)
        
        print(f"\n📊 Final Extraction Results:")
        print(f"  IFSC: {extracted_data['ifsc_code']}")
        print(f"  Account: {extracted_data['account_number']}")
        print(f"  Name: {extracted_data['name']}")
        
        # STEP 3: Matching
        account_match = compare_account_numbers(
            account_number,
            extracted_data["account_number"] if extracted_data["account_number"] else ""
        )
        
        ifsc_match = compare_ifsc_codes(
            ifsc_code,
            extracted_data["ifsc_code"] if extracted_data["ifsc_code"] else ""
        )
        
        name_match = None
        if name:
            name_matcher = NameMatcher(threshold=90)
            name_match = name_matcher.match(name, extracted_data["name"])
        
        # STEP 4: Response
        response = {
            "ifsc_code": extracted_data["ifsc_code"],
            "account_number": extracted_data["account_number"],
            "name": extracted_data["name"],
            "ifsc_code_match": "yes" if ifsc_match else "no",
            "account_number_match": "yes" if account_match else "no",
            "name_match_score": name_match["score"] if name_match else None
        }
        
        return JSONResponse(content=response)
    
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Processing error: {str(e)}")
    finally:
        try:
            shutil.rmtree(temp_dir)
        except:
            pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(router, host="0.0.0.0", port=8000)


#################### GST API ABBREVIATION LOGIC, just in case if required again
####################
from fastapi import FastAPI, File, UploadFile, Form, HTTPException,  APIRouter
from fastapi.responses import JSONResponse
from typing import Optional
import shutil
from pathlib import Path
import os
import tempfile
import re
import json
from typing import Dict
import PyPDF2
from PIL import Image
import pytesseract
from pdf2image import convert_from_path
from datetime import datetime
import numpy as np
from rapidfuzz import fuzz
import base64
import platform
from abbreviations import ABBREVIATION_MAP

# Only set Tesseract path on Windows
if platform.system() == 'Windows':
    pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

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
                return TextExtractor._ocr_pdf_page(file_path, 0)
        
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
            return ""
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
                except:
                    continue
            
            # Combine all extracted text
            combined_text = "\n".join(all_text)
            #print(f"ocr image text {combined_text}")
            return combined_text
            
        except Exception as e:
            return ""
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
        
        # # Extract Trade Name
        # # trade_name_patterns = [
        # #     r'TRADE\s+NAME(?:,\s*IF\s+ANY)?\s*:?\s*\n?\s*([A-Z0-9\/\.\,\&\-\s]{3,100}?)(?=\s*(?:\n|ADDRESS|CONSTITUTION|GSTIN|REGISTRATION|$))'
        # # ]
        
      
        # for pattern in trade_name_patterns:
        #     trade_match = re.search(pattern, text_upper)
        #     if trade_match:
        #         trade_name = trade_match.group(1).strip()
        #         trade_name = re.sub(r'\s+', ' ', trade_name)
        #         if len(trade_name) > 2 and trade_name not in ['NA', 'NOT APPLICABLE', 'NIL', 'NONE']:
        #             data["trade_name"] = trade_name
        #             break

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

    def expand_abbreviations(self, name: str) -> str:
        """
        Expand common business abbreviations
        
        Args:
            name: Normalized lowercase name with spaces
            
        Returns:
            Name with abbreviations expanded
        """
        if not name:
            return ""
        
        # Split into tokens
        tokens = name.split()
        
        # Replace each token if it's in the abbreviation map
        expanded_tokens = []
        for token in tokens:
            # Check if token (with or without period) is in map
            if token in ABBREVIATION_MAP:
                expanded_tokens.append(ABBREVIATION_MAP[token])
            else:
                expanded_tokens.append(token)
        
        # Join back
        return ' '.join(expanded_tokens)

    def normalize_name(self, name: str) -> str:
        """Normalize name for comparison"""
        if not name:
            return ""

        # Step 1: Convert to lowercase
        name = name.lower().strip()

        # Step 2: Remove M/S, M/s prefixes (with or without slash)
        name = re.sub(r'^m/?s\.?\s*', '', name)

        # Step 3: EXPAND ABBREVIATIONS (NEW!)
        name = self.expand_abbreviations(name)

        print(f"After expansion: {name}")        ##############

        # Step 4: Remove special characters but keep spaces
        name = re.sub(r'[^\w\s]', ' ', name)

        # Step 5: Remove extra whitespace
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
        print(f" Simple Ratio: {simple_ratio}")
        print(f" Token Sort Ratio: {token_sort_ratio}")

        # Weighted average
        weighted_average = (
            simple_ratio * 0.70 +
            token_sort_ratio * 0.30
        )

        return weighted_average

    # def get_confidence_level(self, score: float) -> str:
    #     """Get confidence level based on score"""
    #     if score >= 90:
    #         return "high"
    #     elif score >= 75:
    #         return "medium"
    #     else:
    #         return "low"
    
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

# @app.post("/process-gst", tags=["GST"])
@router.post("/process")
async def process_gst_document(
    document_base64: Optional[str] = Form(None),  # For images
    document: Optional[UploadFile] = File(None),  # For PDFs
    legal_name: str = Form(...),
    registration_number: str = Form(...),
    trade_name: Optional[str] = Form(None),
):
    """
    Process GST document and extract data with matching
    
    Args:
        document_base64: Base64 encoded image (for images)
        document: PDF file upload (for PDFs)
        legal_name: Legal name to match (required)
        registration_number: GSTIN to match (required)
        trade_name: Trade name to match (optional)
    
    Returns:
        JSON with extraction, registration_match, and name_matching
    """
    
    # Step 1: Validate that exactly one input is provided
    if not document_base64 and not document:
        raise HTTPException(
            status_code=400,
            detail="Either document_base64 or document file must be provided"
        )
    
    if document_base64 and document:
        raise HTTPException(
            status_code=400,
            detail="Provide either document_base64 OR document file, not both"
        )
    
    temp_dir = tempfile.mkdtemp()
    temp_file_path = None
    
    try:
        # Step 2: Handle base64 image OR PDF file upload
        if document_base64:
            # Handle base64 image
            try:
                if ',' in document_base64:
                    document_base64 = document_base64.split(',')[1]
                
                file_bytes = base64.b64decode(document_base64, validate=True)
            except Exception as e:
                raise HTTPException(
                    status_code=400,
                    detail= "Invalid base64 string"
                )
            
            # Detect file type
            file_ext = None
            if file_bytes.startswith(b'\xff\xd8\xff'):
                file_ext = '.jpg'
            elif file_bytes.startswith(b'\x89PNG'):
                file_ext = '.png'
            else:
                try:
                    img = Image.open(BytesIO(file_bytes))
                    file_ext = f'.{img.format.lower()}'
                    img.close()
                except:
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid image format. Supported: JPG, PNG, TIFF, BMP"
                    )
            
            # Save to temp file
            temp_file_path = os.path.join(temp_dir, f"document{file_ext}")
            with open(temp_file_path, "wb") as f:
                f.write(file_bytes)
        
        else:
            # Handle PDF file upload
            file_ext = Path(document.filename).suffix.lower()
            if file_ext != '.pdf':
                raise HTTPException(
                    status_code=400,
                    detail="Invalid file type. PDF files only for file uploads."
                )
            
            temp_file_path = os.path.join(temp_dir, document.filename)
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(document.file, buffer)
        
        # Step 3: Extract text using TextExtractor
        text_extractor = TextExtractor()
        extracted_text = text_extractor.extract_first_page(temp_file_path)
        
        if not extracted_text or len(extracted_text.strip()) < 20:
            raise HTTPException(
                status_code=400,
                detail="Unable to extract sufficient text from document"
            )
        
        # # Step 5: Verify it's a GST document
        # text_lower = extracted_text.lower()
        # text_upper = extracted_text.upper()
        
        # is_gst = False
        # if ('gstin' in text_lower or 'goods and services tax' in text_lower or
        #     'gst certificate' in text_lower or 'tax payer' in text_lower):
        #     if re.search(r'\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d', text_upper) or \
        #        re.search(r'\d{2}[A-Z]{3,5}\d{4}', text_upper):
        #         is_gst = True
        
        # if not is_gst:
        #     raise HTTPException(
        #         status_code=400,
        #         detail="Not a GST document"
        #     )
        
        # Step 4: Extract GST data
        regex_extractor = RegexExtractor()
        extracted_data = regex_extractor.extract_gst_data(extracted_text)
        
        # If GSTIN not found, treat as invalid GST doc
        if not extracted_data.get("registration_number"):
            raise HTTPException(
                status_code=400,
                detail="Not a valid GST document"
            )

        # Step 5: Compare registration numbers
        registration_match = compare_registration_numbers(
            registration_number, 
            extracted_data["registration_number"]
        )
        
        # Step 6: Name matching
        name_matcher = NameMatcher(threshold=90)
        legal_name_match = name_matcher.match(legal_name, extracted_data["legal_name"])
        
        trade_name_match = None
        if trade_name and extracted_data["trade_name"] != "0":
            trade_name_match = name_matcher.match(trade_name, extracted_data["trade_name"])
        
        # Step 7: Build FLAT response
        response = {
            "legal_name": extracted_data["legal_name"],
            "trade_name": extracted_data["trade_name"],
            "registration_number": extracted_data["registration_number"],
            "type_of_registration": extracted_data["type_of_registration"],
            "validity_from": extracted_data["validity_from"],
            "validity_to": extracted_data["validity_to"],
            "registration_number_match": "yes" if registration_match else "no",
            "legal_name_match_score": legal_name_match["score"]
        }
        
        if trade_name_match is not None:
            response["trade_name_match_score"] = trade_name_match["score"]
        
        return JSONResponse(content=response)
    
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Processing error: {str(e)}")
    finally:
        try:
            shutil.rmtree(temp_dir)
        except:
            pass

# ==================== RUN THE APP ====================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)