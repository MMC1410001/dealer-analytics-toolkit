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
import cv2
from PIL import Image
import easyocr
import numpy as np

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
        
        # 1. Certificate of Incorporation (CHECK FIRST - it contains PAN too!)
        if 'certificate of incorporation' in text_lower or 'registrar of companies' in text_lower:
            if 'cin' in text_lower or 'corporate identity number' in text_lower or \
               'companies act' in text_lower or 'ministry of corporate affairs' in text_lower:
                return 'incorporation'
        
        # 2. GST Certificate detection
        if ('gstin' in text_lower or 'goods and services tax' in text_lower or
            'gst certificate' in text_lower or 'tax payer' in text_lower):
            if re.search(r'\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d', text_upper) or \
               re.search(r'\d{2}[A-Z]{3,5}\d{4}', text_upper):
                return 'gst'
        
        # 3. Udyam Certificate detection
        if ('udyam registration number' in text_lower or 'msme' in text_lower or 
            'udyog aadhaar' in text_lower or 'ministry of micro' in text_lower or
            'udyam' in text_lower):
            return 'udyam'
        
        # 4. Cheque detection - Universal parameters only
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
        
        # 5. PAN Card detection (CHECK LAST - it appears in incorporation too!)
        if ('permanent account number' in text_lower or 'income tax' in text_lower or 
            'pan card' in text_lower):
            if re.search(r'[A-Z]{3,5}\d{4}[A-Z]', text_upper):
                return 'pan'
        
        return None


class TextCleaner:
    """Clean OCR text for better regex matching"""
    
    @staticmethod
    def clean_account_number(text: str) -> str:
        """Fix common OCR errors in account numbers"""
        # Replace common misreads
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
        """Fix A/C misreads: A1C, AIC, alc -> A/C"""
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
                print("⚠️ Failed to convert PDF to image - images is None/empty")
                return ""

            #images[0].save("data/debug_easyocr_fallback.png")
            
            # Convert PIL Image to numpy array for EasyOCR
            #print(f"Converting PIL Image to numpy array...")
            img_array = np.array(images[0])
            
            # Run EasyOCR on the numpy array
            results = self.reader.readtext(img_array, detail=0)
                    
            if not results:
                print("⚠️ No text detected from PDF")
                return ""
            
            # Join all lines with newline
            text = '\n'.join(results)
            print(f"easy ocr pdf text: {text}")
            return text
            
        except Exception as e:
            return ""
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
            result = self._extract_from_pdf(file_path)
            return result
        
        # If image, extract directly
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            try:
                results = self.reader.readtext(file_path, detail=0)
                
                if not results:
                    return ""
                
                # Join all lines with newline
                text = '\n'.join(results)
                print(f"easy ocr pdf/img text:{text}")
                return text
            except Exception as e:
                return ""
        else:
            return ""

class TextExtractor:
    """Extract text from PDF and images with hybrid approach"""
    
    # @staticmethod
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
    #                 print(f"combined text pypdf and ocr:{combined_text}")          #################
        
    #     except Exception as e:
    #         # Fallback to pure OCR
    #         combined_text = TextExtractor._ocr_pdf_page(file_path, 0)
        
    #     return combined_text
    
    @staticmethod
    def extract_two_page(file_path: str) -> str:
        """Extract text from first 2 pages for classification using HYBRID approach"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            try:
                text = ""
                with open(file_path, 'rb') as file:
                    pdf_reader = PyPDF2.PdfReader(file)
                    num_pages = min(len(pdf_reader.pages), 2)
                    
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
                r'--oem 3 --psm 6',   # Uniform block of text-pancard
                r'--oem 3 --psm 3',   # Fully automatic page segmentation
                r'--oem 3 --psm 11',  # Sparse text-cheque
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
            print(f"ocr image text {combined_text}")
            return combined_text
            
        except Exception as e:
            return ""
        finally:
            if image is not None:
                image.close()
       
    # @staticmethod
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
            "ifsc_code": "0",
            "account_number": "0",
            "name": "0"
        }
        
        # Clean text for A/C patterns
        text = TextCleaner.fix_alc_to_ac(text)
        text_upper = text.upper()
        
        # Extract IFSC Code - FIXED: Replace ALL 'O' with '0' in IFSC
        # IFSC format: 4 letters + 0 (always) + 6 alphanumeric = 11 chars total
        # OCR reads digit '0' as letter 'O', so we replace all O with 0
        
        # Pattern: 4 letters + anything that looks like IFSC (11 chars total)
        ifsc_pattern = r'\b([A-Z]{4}[O0][A-Z0-9O]{6})\b'
        ifsc_match = re.search(ifsc_pattern, text_upper)
        
        if ifsc_match:
            ifsc_code = ifsc_match.group(1)
            # Replace ALL 'O' with '0' (OCR mistake correction)
            ifsc_code = ifsc_code.replace('O', '0')
            data["ifsc_code"] = ifsc_code
        
        # Extract Account Number with cleaning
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
                if len(account_num) >= 10:
                    data["account_number"] = account_num
                    break
        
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
        
        # if data["name"] == "0":
        #     print("   ❌ Not found (likely cancelled cheque)")
        
        return data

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
            "permanent_account_number": "0",
            "name": "0",
            "date_of_incorporation": "0"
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
            "name_of_vendor": "0",
            "date_of_incorporation": "0"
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
    def extract_gst_data(text: str) -> Dict:
        """Extract data from GST certificate with improved GSTIN detection"""
        data = {
            "legal_name": "0",
            "trade_name": "0",
            "registration_number": "0",
            "type_of_registration": "0",  
            "validity_from": "0",
            "validity_to": "0"
        }
        
        text_upper = text.upper()
        
        # GSTIN Format: 2 digits + 5 letters + 4 digits + 1 letter + 1 digit + 1 letter + 1 alphanumeric (can be letter OR digit)
        gstin_patterns = [
            # PRIMARY: Registration Number (as shown in document) - FIXED: Last char can be letter or digit
            r'(?:REGISTRATION\s+NUMBER|REG\s*\.?\s*NUMBER)\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9])',
            # FALLBACK: GSTIN variations - FIXED: Last char can be letter or digit
            r'GSTIN\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9])',
            r'(?:GSTIN|GST\s+NO)\s*:?\s*(\d{2}[A-Z]{3,5}\d{4}[A-Z]?\d?[A-Z]?[A-Z0-9]?)',  # Partial
            # LAST RESORT: Any 15-char GSTIN pattern - FIXED
            r'\b(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9])\b',
        ]
        
        for pattern in gstin_patterns:
            gstin_match = re.search(pattern, text_upper)
            if gstin_match:
                data["registration_number"] = gstin_match.group(1)
                break
        
        # Extract Type of Registration (ADDED)
        type_patterns = [
            r'TYPE\s+OF\s+REGISTRATION\s*:?\s*([A-Z][A-Za-z\s]{2,30}?)(?:\s*\n|\s*$|(?=[A-Z]{2,}\s*:))',
            r'REGISTRATION\s+TYPE\s*:?\s*([A-Z][A-Za-z\s]{2,30})',
            r'TYPE\s*:?\s*(REGULAR|COMPOSITION|CASUAL|NON-RESIDENT)',
        ]
        
        for pattern in type_patterns:
            type_match = re.search(pattern, text_upper)
            if type_match:
                reg_type = type_match.group(1).strip()
                reg_type = re.sub(r'\s+', ' ', reg_type)
                if len(reg_type) > 2:
                    data["type_of_registration"] = reg_type
                    break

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
    def extract_udyam_data(text: str) -> Dict:
        """Extract key fields from Udyam Registration Certificate"""

        data = {
            "udyam_registration_number": "0",
            "name_of_enterprise": "0",
            "date_of_udyam_registration": "0"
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


class DocumentProcessor:
    """Main processor to handle document extraction pipeline"""
    
    def __init__(self):
        self.classifier = DocumentClassifier()
        self.text_extractor = TextExtractor()
        self.regex_extractor = RegexExtractor()
        self.easyocr_extractor = None  # Initialize EasyOCR only when needed
    
    def _get_easyocr_extractor(self):
        """Lazy initialization of EasyOCR"""
        if self.easyocr_extractor is None:
            self.easyocr_extractor = EasyOCRExtractor()
        return self.easyocr_extractor
    
    def process_document(self, file_path: str) -> Dict:
        """
        Complete pipeline: extract text -> classify -> extract data
        
        Args:
            file_path: Path to document file
            
        Returns:
            Dictionary with document_type and extracted_data
        """
        result = {
            "file_path": file_path,
            "document_type": None,
            "extracted_data": None,
            "status": "success",
            "error": None
        }
        
        try:
            # Step 1: Extract first 2 pages for classification
            two_pages_text = self.text_extractor.extract_two_page(file_path)
            
            if not two_pages_text or len(two_pages_text.strip()) < 20:
                result["status"] = "error"
                result["error"] = "Unable to extract sufficient text from document"
                return result    
                   
            # Step 2: Classify document (using first 2 pages)
            doc_type = self.classifier.classify(two_pages_text)
            
            # if not doc_type:
            #     result["document_type"] = "unclassified"
            #     result["status"] = "unclassified"
            #     result["error"] = "Document type not recognized. Supported types: GST, PAN, Udyam, Cheque, Incorporation Certificate"
            #     return result
            
            # result["document_type"] = doc_type

            # If classification failed, try EasyOCR as fallback
            if not doc_type:
                file_ext = Path(file_path).suffix.lower()
                
                if file_ext in ['.pdf', '.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
                    # Initialize EasyOCR (lazy)
                    easyocr = self._get_easyocr_extractor()
                    two_pages_text = easyocr.extract_text(file_path)                    
                    # Try classification again with EasyOCR text
                    doc_type = self.classifier.classify(two_pages_text)
            
            # If still unclassified after EasyOCR fallback
            if not doc_type:
                result["document_type"] = "unclassified"
                result["status"] = "unclassified"
                result["error"] = "Document type not recognized. Supported types: GST, PAN, Udyam, Cheque, Incorporation Certificate"
                return result
            
            result["document_type"] = doc_type

            # Step 3: Extract text - USE EASYOCR for PAN and CHEQUE
            if doc_type in ['pan', 'cheque']:
                
                # Initialize EasyOCR (lazy)
                easyocr = self._get_easyocr_extractor()
                
                # Extract text using EasyOCR
                full_text = easyocr.extract_text(file_path)
                #print(f"easyocr text:{full_text}")
                
                if not full_text:
                    result["status"] = "error"
                    result["error"] = "EasyOCR: No text extracted from document"
                    return result
                
            else:
                # Use standard extraction for other document types
                # full_text = self.text_extractor.extract_text(file_path)
                # REUSE the text we already extracted
                full_text = two_pages_text  
            
            # Step 4: Extract structured data using appropriate extractor
            if doc_type == 'cheque':
                # Use EasyOCR-based extractor
                extracted_data = ChequeExtractor.extract(full_text)
            elif doc_type == 'pan':
                # Use EasyOCR-based extractor
                extracted_data = PANExtractor.extract(full_text)
            elif doc_type == 'incorporation':
                extracted_data = self.regex_extractor.extract_incorporation_data(full_text)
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
            
        except Exception as e:
            result["status"] = "error"
            result["error"] = str(e)
        
        return result
    
    def process_multiple_documents(self, file_paths: List[str]) -> List[Dict]:
        """Process multiple documents"""
        results = []
        for file_path in file_paths:
            result = self.process_document(file_path)
            results.append(result)
        return results


# Example usage
if __name__ == "__main__":
    # Initialize processor
    processor = DocumentProcessor()
    
    # Single document processing
    # result = processor.process_document("data/PAN-Business.jpg")          
    # print(json.dumps(result, indent=2))
    
    # Multiple documents processing
    documents = [
        #"data/Acmetech GST Certificate.pdf",
        #"data/gst_tradename.png",
        # "data/Acmetech Certificate of Incorporation.pdf",
        # "data/Udyam Certificate.pdf",
        "data/Acmetech Cancelled Cheque.jpg", 
        #"data/Acmetech Pan card.pdf",
        #"data/PAN-Business.jpg",
        # "data/Udyam Registration Certificate_example.pdf",
        # "data/udyam_noms.pdf",
        # "data/1.pdf",
        #"data/cheque.jpg",
        #"data/cheque_1.jpeg",
        #"data/1.pdf",
        #"data/acmetech Pan card.png",
        #"data/Male_Female Married - Will.docx.pdf",
    ]
    
    results = processor.process_multiple_documents(documents)
    
    # Print results
    for result in results:
        print(json.dumps(result, indent=2))