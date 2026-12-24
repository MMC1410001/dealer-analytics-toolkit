import re
import json
from typing import Dict, List, Optional
from pathlib import Path
import PyPDF2
from PIL import Image, ImageEnhance
import pytesseract
from pdf2image import convert_from_path
from dotenv import load_dotenv
import os
from datetime import datetime
import cv2
from PIL import Image

# Load environment variables from .env file
load_dotenv()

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


class TextExtractor:
    """Extract text from PDF and images with hybrid approach"""
    
    @staticmethod
    def extract_from_pdf(file_path: str, max_pages: int = 2) -> str:
        """Extract text from PDF using HYBRID approach (PyPDF2 + OCR)"""
        combined_text = ""
        
        try:
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                num_pages = min(len(pdf_reader.pages), max_pages)
                
                for page_num in range(num_pages):
                    page = pdf_reader.pages[page_num]
                    pypdf_text = page.extract_text()
                    
                    # HYBRID APPROACH: Always do OCR and combine with PyPDF2 text
                    ocr_text = TextExtractor._ocr_pdf_page(file_path, page_num)
                    
                    # Combine both texts - OCR might catch what PyPDF2 missed
                    page_text = pypdf_text + "\n" + ocr_text
                    combined_text += page_text + "\n"
                    print(f"combined text:{combined_text}")          #################
                    print(f"Page {page_num+1} - PyPDF2 length: {len(pypdf_text)}, OCR length: {len(ocr_text)}")
        
        except Exception as e:
            print(f"Error extracting PDF text: {e}")
            # Fallback to pure OCR
            combined_text = TextExtractor._ocr_pdf_page(file_path, 0)
        
        return combined_text
    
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
                        
                print(f"Classification text extracted (total length): {len(text)}")
                print(f"ocr text:{text}")
                return text
            except Exception as e:
                print(f"Error extracting first 2 pages from PDF: {e}")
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
                print(f"OCR text extracted (length {len(text)})")
                return text
        except Exception as e:
            print(f"Error in OCR of PDF page: {e}")
            return ""
        finally:
            if images:
                for img in images:
                    img.close()
        return ""
    
    # @staticmethod   (by not using custom config - was able to extract pan card name and other missing details for cheque)
    # def extract_from_image(file_path: str) -> str:
    #     """Extract text from image using Tesseract OCR with better config"""
    #     image = None
    #     try:
    #         image = Image.open(file_path)
    #         # Use original image without any preprocessing
    #         #custom_config = r'--oem 3 --psm 6'
    #         text = pytesseract.image_to_string(image)#, config=custom_config)
    #         print(f"ocr image text {text}")                ################
    #         return text
    #     except Exception as e:
    #         print(f"Error extracting image text: {e}")
    #         return ""
    #     finally:
    #         if image is not None:
    #             image.close()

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
            print(f"ocr image text {combined_text}")
            return combined_text
            
        except Exception as e:
            print(f"Error extracting image text: {e}")
            return ""
        finally:
            if image is not None:
                image.close()
       
    @staticmethod
    def extract_text(file_path: str) -> str:
        """Main method to extract text based on file type"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            return TextExtractor.extract_from_pdf(file_path)
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            return TextExtractor.extract_from_image(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_ext}")


class RegexExtractor:
    """Extract structured data using regex patterns"""
    
    @staticmethod
    def clean_text(text: str) -> str:
        """Clean and normalize text"""
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    
    @staticmethod
    def extract_cheque_data(text: str) -> Dict:
        """Extract data from cheque using improved regex"""
        data = {
            "ifsc_code": "0",
            "account_number": "0",
            "name": "0"
        }
        
        text_upper = text.upper()
        
        # Extract IFSC Code
        ifsc_pattern = r'\b([A-Z]{4}0[A-Z0-9]{6})\b'
        ifsc_match = re.search(ifsc_pattern, text_upper)
        if ifsc_match:
            data["ifsc_code"] = ifsc_match.group(1)
        
        # Extract Account Number - improved patterns
        ac_patterns = [
            r'A/?C\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'ACCOUNT\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'(?:A/C|ACCOUNT)\s+(\d{9,18})',
            r'(?:NUMBER|NO\.?)\s*:?\s*(\d{11,18})',
            r'\b(\d{11,18})\b'
        ]
        
        for pattern in ac_patterns:
            ac_match = re.search(pattern, text_upper)
            if ac_match:
                account_num = ac_match.group(1)
                if len(account_num) >= 10:
                    data["account_number"] = account_num
                    break
        
        # Extract Name
        name_patterns = [
            r'PAY\s+TO\s+THE\s+ORDER\s+OF\s+([A-Z\s\.]+?)(?:\s+OR|\s+BEARER|\s*\n|\s+RS|\s+RUPEES)',
            r'PAY\s+([A-Z\s\.]+?)(?:\s+OR|\s+BEARER|\s*\n|\s+RS|\s+RUPEES)',
            r'(?:PAY|PAYEE)\s*:?\s*([A-Z][A-Z\s\.]{3,40}?)(?:\s+OR|\s*\n|\s+RS)'
        ]
        
        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                name = re.sub(r'\s+', ' ', name)
                if len(name) > 2 and not name.isdigit():
                    data["name"] = name
                    break
        
        return data
    
    @staticmethod
    def extract_pan_data(text: str) -> Dict:
        """Extract data from PAN card with improved patterns"""
        data = {
            "permanent_account_number": "0",
            "name": "0",
            "date_of_incorporation": "0"
        }
        
        text_upper = text.upper()
        
        # Extract PAN
        pan_pattern = r'\b([A-Z]{5}[0-9]{4}[A-Z])\b'
        pan_match = re.search(pan_pattern, text_upper)
        if pan_match:
            data["permanent_account_number"] = pan_match.group(1)
        
        # Extract Name - improved patterns
        name_patterns = [
            r'NAME\s*:?\s*([A-Z][A-Z\s\.]{2,50}?)(?:\s+FATHER|DOB|DATE|PERMANENT|\n)',
            r'NAME\s+([A-Z][A-Z\s\.]{2,50}?)(?:\s+FATHER|DOB|DATE|PERMANENT)',
            r'(?:NAME|TAXPAYER)\s*:?\s*([A-Z][A-Z\s\.]{2,50})',
        ]
        
        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                name = re.sub(r'\s+', ' ', name)
                if len(name) > 2:
                    data["name"] = name
                    break
        
        # Extract Date of Incorporation - IMPROVED with more formats
        date_patterns = [
            r'(?:DATE\s+OF\s+INCORPORATION|INCORPORATION\s+DATE|DATE\s+OF\s+FORMATION)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'(?:INCORPORATION|FORMATION).*?(\d{2}[/-]\d{2}[/-]\d{4})',
            # New: Check for DD/MM/YYYY format anywhere
            r'(\d{2}/\d{2}/\d{4})',
        ]
        
        for pattern in date_patterns:
            date_match = re.search(pattern, text_upper)
            if date_match:
                date_str = date_match.group(1)
                data["date_of_incorporation"] = RegexExtractor.normalize_date(date_str)
                break
        
        return data
    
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
        """Extract data from Udyam certificate with improved patterns"""
        data = {
            "udyam_registration_number": "0",
            "name_of_enterprise": "0",
            "date_of_udyam_registration": "0"
        }
        
        text_upper = text.upper()
        
        # IMPROVED Udyam Number extraction
        udyam_patterns = [
            r'(UDYAM-[A-Z]{2}-\d{2}-\d{7})',
            r'UDYAM\s+REGISTRATION\s+NUMBER\s*:?\s*(UDYAM-[A-Z]{2}-\d{2}-\d{7})',
            r'(?:REGISTRATION\s+NUMBER|REG\s*\.?\s*NO)\s*:?\s*(UDYAM-[A-Z]{2}-\d{2}-\d{7})',
            # Partial match if format is broken
            r'UDY[A-Z]*\s*-?\s*([A-Z]{2})\s*-?\s*(\d{2})\s*-?\s*(\d{7})',
        ]
        
        for pattern in udyam_patterns:
            udyam_match = re.search(pattern, text_upper)
            if udyam_match:
                if len(udyam_match.groups()) == 1:
                    data["udyam_registration_number"] = udyam_match.group(1)
                else:
                    # Reconstruct from parts
                    data["udyam_registration_number"] = f"UDYAM-{udyam_match.group(1)}-{udyam_match.group(2)}-{udyam_match.group(3)}"
                break
        
        # Extract Name of Enterprise - IMPROVED
        name_patterns = [
            r'(?:NAME\s+OF\s+ENTERPRISE|ENTERPRISE\s+NAME)\s*:?\s*([A-Z][A-Z\s\.\,\&\-/]{3,100}?)(?:\s+TYPE|\s+MAJOR|\s+ADDRESS|\s+SOCIAL|\n)',
            r'ENTERPRISE\s+NAME\s*:?\s*([A-Z][A-Z\s\.\,\&\-/]{3,100})',
            r'NAME\s*:?\s*([A-Z][A-Z\s\.\,\&\-/]{3,100}?)(?:\s+TYPE|\s+ACTIVITY)',
            # Look for "M/S" pattern (common in business names)
            r'M/S\s+([A-Z][A-Z\s\.\,\&\-/]{3,100}?)(?:\s+TYPE|\s+MAJOR|\s+ADDRESS|\n)',
        ]
        
        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                name = re.sub(r'\s+', ' ', name)
                if len(name) > 3:
                    data["name_of_enterprise"] = name
                    break
        
        # Extract Date of Registration - IMPROVED
        date_patterns = [
            r'(?:DATE\s+OF\s+UDYAM\s+REGISTRATION|UDYAM\s+REGISTRATION\s+DATE|REGISTRATION\s+DATE)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'REGISTERED\s+ON\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'DATE\s+OF\s+REGISTRATION\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            # Look for any date near "registration"
            r'REGISTRATION.*?(\d{2}[/-]\d{2}[/-]\d{4})',
        ]
        
        for pattern in date_patterns:
            date_match = re.search(pattern, text_upper)
            if date_match:
                data["date_of_udyam_registration"] = RegexExtractor.normalize_date(date_match.group(1))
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
            first_page_text = self.text_extractor.extract_two_page(file_path)
            
            if not first_page_text or len(first_page_text.strip()) < 20:
                result["status"] = "error"
                result["error"] = "Unable to extract sufficient text from document"
                return result
            
            # Step 2: Classify document (using first 2 pages)
            doc_type = self.classifier.classify(first_page_text)
            
            if not doc_type:
                result["document_type"] = "unclassified"
                result["status"] = "unclassified"
                result["error"] = "Document type not recognized. Supported types: GST, PAN, Udyam, Cheque, Incorporation Certificate"
                return result
            
            result["document_type"] = doc_type
            
            # Step 3: Extract full text (up to 2 pages) for data extraction
            full_text = self.text_extractor.extract_text(file_path)
            
            # Step 4: Extract structured data using regex
            if doc_type == 'cheque':
                extracted_data = self.regex_extractor.extract_cheque_data(full_text)
            elif doc_type == 'pan':
                extracted_data = self.regex_extractor.extract_pan_data(full_text)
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
            print(f"Processing error: {e}")
        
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
        #"data/PAN-Business.jpg",
        "data/Udyam Certificate.pdf",
        #"data/Acmetech Cancelled Cheque.jpg", 
        # "data/Acmetech Certificate of Incorporation.pdf",
        # "data/1.pdf",
        #"data/cheque.jpg",
        #"data/cheque_1.jpeg",
        #"data/1.pdf",
        #"data/acmetech Pan card.png",
    ]
    
    results = processor.process_multiple_documents(documents)
    
    # Print results
    for result in results:
        print(json.dumps(result, indent=2))

# this code is not working for cheque, specifically for name parameter (even after preprocesing ocr is extracting incorrect spelling)
# hence switched to easyocr its extarction is dope compared to tesseract , works best for cheque and pan 

# tried converting to grayscale and increasing dpi to 300 and enhancing contrast to 2 - worst no result at all
# tried grayscale,resize(interpolation=cv2.INTER_CUBIC), noise removal(bilateralFilter), Adaptive threshold (removes background patterns) - again gibberish, worst

