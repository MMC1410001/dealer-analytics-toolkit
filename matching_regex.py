import re
import json
from typing import Dict, List, Optional
from pathlib import Path
import PyPDF2
from PIL import Image, ImageEnhance
import pytesseract
from pdf2image import convert_from_path
import os
from datetime import datetime
from PIL import Image
import easyocr
import numpy as np
from rapidfuzz import fuzz
from abbreviations import ABBREVIATION_MAP

pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

class DocumentClassifier:
    """Rule-based document type detection"""
    
    @staticmethod
    def classify(text: str) -> Optional[str]:
        """
        Classify document based on keywords and patterns in first page text
        Returns: document type or None
        """
        text_lower = text.lower()
        text_upper = text.upper()
        
        # IMPORTANT: Check in order of specificity (most specific first)
        
        # 1. GST Certificate detection
        if ('gstin' in text_lower or 'goods and services tax' in text_lower or
            'gst certificate' in text_lower or 'tax payer' in text_lower):
            if re.search(r'\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d', text_upper) or \
               re.search(r'\d{2}[A-Z]{3,5}\d{4}', text_upper):
                return 'gst'
        
        # 2. Udyam Certificate detection
        if ('udyam registration number' in text_lower or 'msme' in text_lower or 
            'udyog aadhaar' in text_lower or 'ministry of micro' in text_lower or
            'udyam' in text_lower):
            return 'udyam'
        
        # 3. Cheque detection - Universal parameters only
        has_micr_pattern = re.search(r'\d{9}', text)
        has_ifsc = re.search(r'[A-Z]{4}0[A-Z0-9]{6}', text_upper)
        has_pay_to = 'pay to' in text_lower or 'pay' in text_lower
        has_rupees = 'rupees' in text_lower or 'rs.' in text_lower or 'rs ' in text_lower
        
        cheque_indicators = sum([
            bool(has_micr_pattern),
            bool(has_ifsc),
            bool(has_pay_to),
            bool(has_rupees)
        ])
        
        if cheque_indicators >= 2:
            return 'cheque'
        
        # 4. PAN Card detection
        if ('permanent account number' in text_lower or 'income tax' in text_lower or 
            'pan card' in text_lower):
            if re.search(r'[A-Z]{3,5}\d{4}[A-Z]', text_upper):
                return 'pan'
        
        return None

class EasyOCRExtractor:
    """Extract text using EasyOCR"""
    
    def __init__(self):
        print("🔄 Initializing EasyOCR reader...")
        self.reader = easyocr.Reader(['en'], gpu=False)
        print("✅ EasyOCR ready!")
    
    def _extract_from_pdf(self, pdf_path: str) -> str:
        """Extract text from PDF by converting to image first"""
        images = None
        try:            
            # Convert first page of PDF to image with high DPI
            images = convert_from_path(
                pdf_path, 
                first_page=1, 
                last_page=1,
                dpi=300
            )
            
            if not images:
                print("⚠️ Failed to convert PDF to image")
                return ""
            
            # Convert PIL Image to numpy array for EasyOCR
            img_array = np.array(images[0])
            
            # Run EasyOCR on the numpy array
            results = self.reader.readtext(img_array, detail=0)
            
            if not results:
                return ""
            
            # Join all lines with newline
            text = '\n'.join(results)
            #print(f"easy ocr pdf text: {text}")
            return text
            
        except Exception as e:
            return ""
        finally:
            if images:
                for img in images:
                    img.close()
    
    def extract_text(self, file_path: str) -> str:
        """Extract text from image or PDF"""
        print(f"\n📄 Extracting text from: {file_path}")
        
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
                return ""
        else:
            return ""


class TextExtractor:
    """Extract text from PDF and images with hybrid approach"""
    
    # @staticmethod   irrelevant as we are using only first page text
    # def extract_from_pdf(file_path: str, max_pages: int = 2) -> str:
    #     """Extract text from PDF using HYBRID approach (PyPDF2 + OCR)"""
    #     combined_text = ""
        
    #     try:
    #         with open(file_path, 'rb') as file:
    #             pdf_reader = PyPDF2.PdfReader(file)
    #             num_pages = min(len(pdf_reader.pages), max_pages)
                
    #             for page_num in range(num_pages):
    #                 page = pdf_reader.pages[page_num]
    #                 pypdf_text = page.extract_text()
                    
    #                 # HYBRID APPROACH: Always do OCR and combine with PyPDF2 text
    #                 ocr_text = TextExtractor._ocr_pdf_page(file_path, page_num)
                    
    #                 # Combine both texts - OCR might catch what PyPDF2 missed
    #                 page_text = pypdf_text + "\n" + ocr_text
    #                 combined_text += page_text + "\n"
    #                 print(f"combined text:{combined_text}")
        
    #     except Exception as e:
    #         # Fallback to pure OCR
    #         combined_text = TextExtractor._ocr_pdf_page(file_path, 0)
        
    #     return combined_text
    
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
    
    # @staticmethod   
    # def _ocr_pdf_page(pdf_path: str, page_num: int) -> str:
    #     """OCR a specific PDF page with better configuration"""
    #     images = None
    #     try:
    #         # Convert PDF page to image with higher DPI for better OCR
    #         images = convert_from_path(
    #             pdf_path, 
    #             first_page=page_num+1, 
    #             last_page=page_num+1,
    #             dpi=300
    #         )
    #         if images:
    #             # Try multiple OCR configs and combine results
    #             configs = [
    #                 r'--oem 3 --psm 6',   # pan card/ID card (single text block)
    #                 r'--oem 3 --psm 3',   # default
    #                 r'--oem 3 --psm 11',  # cheque/sparse scattered text
    #             ]
                
    #             all_text = []
    #             for config in configs:
    #                 try:
    #                     text = pytesseract.image_to_string(images[0], config=config)
    #                     if text.strip():
    #                         all_text.append(text)
    #                 except:
    #                     continue
                
    #             # Combine all extracted text
    #             combined_text = "\n".join(all_text)
    #             return combined_text
    #     except Exception as e:
    #         return ""
    #     finally:
    #         if images:
    #             for img in images:
    #                 img.close()
    #     return ""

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
       
    # @staticmethod    irrelevant as we are using only first page text
    # def extract_text(file_path: str) -> str:
    #     """Main method to extract text based on file type"""
    #     file_ext = Path(file_path).suffix.lower()
        
    #     if file_ext == '.pdf':
    #         return TextExtractor.extract_from_pdf(file_path)
    #     elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
    #         return TextExtractor.extract_from_image(file_path)
    #     else:
    #         raise ValueError(f"Unsupported file type: {file_ext}")


class ChequeExtractor:
    """Extract cheque data using regex - EasyOCR version"""
    
    @staticmethod
    def extract(text: str) -> Dict:
        """Extract cheque data"""
        data = {
            "name": "0"
        }
        
        # Clean text for A/C patterns
        text_upper = text.upper()
        
        # Extract Name - IMPROVED patterns with validation
        name_patterns = [
            # Pattern 1: PAY TO THE ORDER OF [NAME] OR BEARER
            r'PAY\s+TO\s+THE\s+ORDER\s+OF\s+([A-Z][A-Z\s\.]{2,50}?)(?:\s+OR\s+BEARER|\s+ORBEARER|\s+OR|\s+BEARER)',
            # Pattern 2: PAY [NAME] OR BEARER
            r'PAY\s+([A-Z][A-Z\s\.]{2,50}?)(?:\s+OR\s+BEARER|\s+ORBEARER|\s+OR|\s+BEARER)',
            # Pattern 3: Just after PAY, before RUPEES/RS
            r'PAY\s+([A-Z][A-Z\s\.]{3,50}?)(?:\s+RUPEES|\s+RS\.|\s+RS\s)',
            # Pattern 4: PAYEE: [NAME]
            r'(?:PAY|PAYEE)\s*:?\s*([A-Z][A-Z\s\.]{3,40}?)(?:\s+OR|\s*\n|\s+RS)',
        ]
        
        # Blacklist of invalid names (common cheque artifacts)
        invalid_names = [
            'OR ORDER', 'ORDER', 'OR BEARER', 'BEARER', 'ORBEARER', 
            'RUPEES', 'RS', 'OR', 'THE ORDER OF'
        ]
        
        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                # Clean up name
                name = re.sub(r'\s+', ' ', name)
                # Remove "ORBEARER" if attached
                name = re.sub(r'ORBEARER.*', '', name).strip()
                name = re.sub(r'OR\s+BEARER.*', '', name).strip()
                name = re.sub(r'RUPEES.*', '', name).strip()
                name = re.sub(r'OR\s+ORDER.*', '', name).strip()
                name = re.sub(r'ORDER.*', '', name).strip()
                
                # Validate: Not in blacklist, not digits, reasonable length
                if (len(name) > 2 and 
                    not name.isdigit() and 
                    name not in invalid_names and
                    not any(invalid in name for invalid in invalid_names)):
                    data["name"] = name
                    break
        
        return data


class PANExtractor:
    """Extract PAN card data using regex - EasyOCR version"""

    @staticmethod
    def extract(text: str) -> Dict:
        """Extract PAN data"""
        data = {
            "name": "0"
        }
        
        text_upper = text.upper()
        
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
        
        return data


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
            "legal_name": "0"
        }
        
        text_upper = text.upper()
        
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
            r'(?:TRADE\s+NAME|TRADING\s+AS)\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{2,100}?)(?:\s+ADDRESS|\s+GSTIN|\s+VALIDITY|\n)',
            r'TRADE\s+NAME\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{2,100})',
        ]
        
        for pattern in trade_name_patterns:
            trade_match = re.search(pattern, text_upper)
            if trade_match:
                trade_name = trade_match.group(1).strip()
                trade_name = re.sub(r'\s+', ' ', trade_name)
                if len(trade_name) > 2 and trade_name not in ['NA', 'NOT APPLICABLE', 'NIL', 'NONE']:
                    data["trade_name"] = trade_name
                    break
        
        return data
    
    @staticmethod
    def extract_udyam_data(text: str) -> Dict:
        """Extract key fields from Udyam Registration Certificate"""

        data = {
            "name_of_enterprise": "0"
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

        return data

# class NameMatcher:
#     """Fuzzy matching for business names"""

#     def __init__(self, threshold: int = 90):
#         """
#         Initialize matcher with threshold

#         Args:
#             threshold: Minimum score for a match (default 90)
#         """
#         self.threshold = threshold

#     def normalize_name(self, name: str) -> str:
#         """Normalize name for comparison"""
#         if not name:
#             return ""

#         # Convert to lowercase
#         name = name.lower().strip()

#         # Remove M/S, M/s prefixes
#         name = re.sub(r'^m/s\.?\s*', '', name)

#         # Remove special characters but keep spaces
#         name = re.sub(r'[^\w\s]', ' ', name)

#         # Remove extra whitespace
#         name = ' '.join(name.split())

#         return name.strip()

#     def calculate_similarity(self, name1: str, name2: str) -> float:
#         """Calculate fuzzy matching score (weighted average)"""
#         norm1 = self.normalize_name(name1)
#         norm2 = self.normalize_name(name2)

#         # Calculate fuzzy scores
#         simple_ratio = fuzz.ratio(norm1, norm2)
#         token_sort_ratio = fuzz.token_sort_ratio(norm1, norm2)
#         #token_set_ratio = fuzz.token_set_ratio(norm1, norm2)

#         # FOR DEBUGGING 
#         print(f"Individual Fuzzy Scores:")
#         print(f"   Simple Ratio:      {simple_ratio}")
#         print(f"   Token Sort Ratio:  {token_sort_ratio}")
#         #print(f"   Token Set Ratio:   {token_set_ratio}")

#         # Weighted average
#         weighted_average = (
#             simple_ratio * 0.70 +    # 0,50
#             token_sort_ratio * 0.30 
#             #token_set_ratio * 0.20
#         )

#         return weighted_average

#     def get_confidence_level(self, score: float) -> str:
#         """Get confidence level based on score"""
#         if score >= 90:
#             return "high"
#         elif score >= 75:
#             return "medium"
#         else:
#             return "low"
    
#     def match(self, input_name: str, extracted_name: str) -> Dict:
#         """Match input name with extracted name and return result"""
#         if not input_name or not extracted_name or extracted_name == "0":
#             return {
#                 "matched": False,
#                 "input_name": input_name,
#                 "score": None,
#                 "confidence": None,
#                 "message": "Invalid or missing name data"
#             }
        
#         score = self.calculate_similarity(input_name, extracted_name)
#         is_match = score >= self.threshold
#         confidence = self.get_confidence_level(score)
        
#         return {
#             "input_name": input_name,
#             "matched": is_match,
#             "score": round(score, 1),
#             "confidence": confidence
#         }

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

        # Step 2: Remove M/S, M/s prefixes
        name = re.sub(r'^m/s\.?\s*', '', name)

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

        # FOR DEBUGGING 
        # print(f"\n🔍 Name Matching Debug:")
        # print(f"   Original 1: {name1}")
        # print(f"   Original 2: {name2}")
        # print(f"   Normalized 1: {norm1}")
        # print(f"   Normalized 2: {norm2}")
        print(f" Simple Ratio: {simple_ratio}")
        print(f" Token Sort Ratio: {token_sort_ratio}")

        # Weighted average
        weighted_average = (
            simple_ratio * 0.70 +
            token_sort_ratio * 0.30
        )

        return weighted_average

    def get_confidence_level(self, score: float) -> str:
        """Get confidence level based on score"""
        if score >= 90:
            return "high"
        elif score >= 75:
            return "medium"
        else:
            return "low"
    
    def match(self, input_name: str, extracted_name: str) -> Dict:
        """Match input name with extracted name and return result"""
        if not input_name or not extracted_name or extracted_name == "0":
            return {
                "matched": False,
                "input_name": input_name,
                "score": None,
                "confidence": None,
                "message": "Invalid or missing name data"
            }
        
        score = self.calculate_similarity(input_name, extracted_name)
        is_match = score >= self.threshold
        confidence = self.get_confidence_level(score)
        
        return {
            "input_name": input_name,
            "matched": is_match,
            "score": round(score, 1),
            "confidence": confidence
        }

class DocumentProcessor:
    """Main processor to handle document extraction pipeline"""
    
    def __init__(self):
        self.classifier = DocumentClassifier()
        self.text_extractor = TextExtractor()
        self.regex_extractor = RegexExtractor()
        self.easyocr_extractor = None
        self.name_matcher = NameMatcher(threshold=90)
    
    def _get_easyocr_extractor(self):
        """Lazy initialization of EasyOCR"""
        if self.easyocr_extractor is None:
            self.easyocr_extractor = EasyOCRExtractor()
        return self.easyocr_extractor
    
    def process_document(self, file_path: str, user_input_name: str = None) -> Dict:
        """
        Complete pipeline: extract text -> classify -> extract data -> match name
        
        Args:
            file_path: Path to document file
            user_input_name: User provided name for matching (optional)
            
        Returns:
            Dictionary with document_type, extracted_data, and name_match_result
        """
        result = {
            "file_path": file_path,
            "document_type": None,
            "extracted_data": None,
            "status": "success",
            "error": None
        }
        
        try:
            # Step 1: Extract first page for classification - Try Tesseract first
            first_page_text = self.text_extractor.extract_first_page(file_path)
            
            if not first_page_text or len(first_page_text.strip()) < 20:
                result["status"] = "error"
                result["error"] = "Unable to extract sufficient text from document"
                return result
            
            # Step 2: Classify document (using Tesseract text)
            doc_type = self.classifier.classify(first_page_text)
            
            # If classification failed, try EasyOCR as fallback
            if not doc_type:
                file_ext = Path(file_path).suffix.lower()
                
                if file_ext in ['.pdf', '.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
                    # Initialize EasyOCR (lazy)
                    easyocr = self._get_easyocr_extractor()
                    first_page_text = easyocr.extract_text(file_path)                    
                    # Try classification again with EasyOCR text
                    doc_type = self.classifier.classify(first_page_text)
            
            # If still unclassified after EasyOCR fallback
            if not doc_type:
                result["document_type"] = "unclassified"
                result["status"] = "unclassified"
                result["error"] = "Document type not recognized. Supported types: GST, PAN, Udyam, Cheque"
                return result
            
            result["document_type"] = doc_type
            
            # Step 3: Extract text - USE EASYOCR for PAN and CHEQUE
            if doc_type in ['pan', 'cheque']:
                
                # Initialize EasyOCR (lazy)
                easyocr = self._get_easyocr_extractor()
                
                # Extract text using EasyOCR
                full_text = easyocr.extract_text(file_path)
                
                if not full_text:
                    result["status"] = "error"
                    result["error"] = "EasyOCR: No text extracted from document"
                    return result
    
            else:
                # Reuse Tesseract text for GST and Udyam (no re-extraction)
                full_text = first_page_text
            
            # Step 4: Extract structured data using appropriate extractor
            if doc_type == 'cheque':
                # Use EasyOCR-based extractor
                extracted_data = ChequeExtractor.extract(full_text)
            elif doc_type == 'pan':
                # Use EasyOCR-based extractor
                extracted_data = PANExtractor.extract(full_text)
            elif doc_type == 'gst':
                extracted_data = self.regex_extractor.extract_gst_data(full_text)
            elif doc_type == 'udyam':
                extracted_data = self.regex_extractor.extract_udyam_data(full_text)
            else:
                extracted_data = {"error": f"Unknown document type: {doc_type}"}
            
            if "error" in extracted_data:
                result["status"] = "error"
                result["error"] = extracted_data["error"]
            else:
                result["extracted_data"] = extracted_data
                result["status"] = "classified"
                
               # Step 5: Perform name matching if user input provided
                if user_input_name:
                    extracted_name = extracted_data.get("name") or extracted_data.get("legal_name") or extracted_data.get("name_of_enterprise")
                    
                    if extracted_name and extracted_name != "0":
                        match_result = self.name_matcher.match(user_input_name, extracted_name)
                        result["name_match"] = match_result
                    else:
                        result["name_match"] = {
                            "input_name": user_input_name,
                            "matched": False,
                            "score": None,
                            "confidence": None,
                            "message": "No name extracted from document"
                        }
        
        except Exception as e:
            result["status"] = "error"
            result["error"] = str(e)
            print(f"Processing error: {e}")
        
        # Remove null error field for cleaner JSON
        if result["error"] is None:
            del result["error"]
        
        return result
    
    def process_multiple_documents(self, file_paths: List[str], user_input_name: str = None) -> List[Dict]:
        """Process multiple documents with name matching"""
        results = []
        for file_path in file_paths:
            result = self.process_document(file_path, user_input_name)
            results.append(result)
        return results


# Example usage
if __name__ == "__main__":
    # Initialize processor
    processor = DocumentProcessor()
    
    # User input name
    user_name = "samsung technologies private limited"
    
    # Multiple documents processing with name matching
    documents = [
        "data/Acmetech GST Certificate.pdf",
        #"data/Acmetech Pan card.pdf",
        #"data/Udyam Certificate.pdf",
        # "data/Acmetech Cancelled Cheque.jpg",
        #'data/Male_Female Married - Will.docx.pdf'
    ]
    
    results = processor.process_multiple_documents(documents, user_input_name=user_name)
    
    # Print results as JSON
    print(json.dumps(results, indent=2))