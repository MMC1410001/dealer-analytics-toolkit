# import easyocr

# def ocr_text_only(image_path):
#     print("\n==============================")
#     print(f"TEXT EXTRACTED FROM: {image_path}")
#     print("==============================\n")

#     reader = easyocr.Reader(['en'], gpu=False)
#     results = reader.readtext(image_path, detail=0)

#     if not results:
#         print("No text detected")
#         return

#     for line in results:
#         print(line)


# if __name__ == "__main__":
#     #ocr_text_only(r"data/PAN-Business.jpg")
#     ocr_text_only(r"data/Acmetech Cancelled Cheque.jpg")


# CODE-2
import easyocr
import re
import json
from typing import Dict
from datetime import datetime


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
    
    def extract_text(self, image_path: str) -> str:
        """Extract text from image"""
        print(f"\n📄 Extracting text from: {image_path}")
        results = self.reader.readtext(image_path, detail=0)
        
        if not results:
            print("⚠️ No text detected")
            return ""
        
        # Join all lines with newline
        text = '\n'.join(results)
        print(f"✅ Extracted {len(results)} lines of text")
        return text


class ChequeExtractor:
    """Extract cheque data using regex"""
    
    @staticmethod
    def extract(text: str) -> Dict:
        """Extract cheque data"""
        data = {
            "ifsc_code": "0",
            "account_number": "0",
            "payee_name": "0"
        }
        
        # Clean text for A/C patterns
        text = TextCleaner.fix_alc_to_ac(text)
        text_upper = text.upper()
        
        print("\n🔍 Extracting IFSC Code...")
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
            print(f"   ✅ Found: {data['ifsc_code']}")
        else:
            print("   ❌ Not found")
        
        print("\n🔍 Extracting Account Number...")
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
                    print(f"   ✅ Found: {data['account_number']}")
                    break
        
        if data["account_number"] == "0":
            print("   ❌ Not found")
        
        print("\n🔍 Extracting Payee Name...")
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
                    data["payee_name"] = name
                    print(f"   ✅ Found: {data['payee_name']}")
                    break
        
        if data["payee_name"] == "0":
            print("   ❌ Not found (likely cancelled cheque)")
        
        return data



class PANExtractor:
    """Extract PAN card data using regex"""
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
        
        print("\n🔍 Extracting PAN Number...")
        
        # Clean OCR errors in PAN format (position-aware)
        pan_text = PANExtractor.clean_pan_ocr_errors(text_upper)
        
        # Extract PAN - Simple, strict pattern
        pan_pattern = r'\b([A-Z]{5}[0-9]{4}[A-Z])\b'
        pan_match = re.search(pan_pattern, pan_text)
        
        if pan_match:
            data["permanent_account_number"] = pan_match.group(1)
            print(f"   ✅ Found: {data['permanent_account_number']}")
        else:
            print("   ❌ Not found")
        
        print("\n🔍 Extracting Name...")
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
                    print(f"   ✅ Found: {data['name']}")
                    break
        
        if data["name"] == "0":
            print("   ❌ Not found")
        
        print("\n🔍 Extracting Date of Birth/Incorporation...")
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
                print(f"   ✅ Found: {data['date_of_incorporation']}")
                break
        
        if data["date_of_incorporation"] == "0":
            print("   ❌ Not found")
        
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

def extract_cheque(image_path: str) -> Dict:
    """Complete cheque extraction pipeline"""
    print("\n" + "="*60)
    print("🏦 CHEQUE EXTRACTION")
    print("="*60)
    
    # Initialize OCR
    ocr = EasyOCRExtractor()
    
    # Extract text
    text = ocr.extract_text(image_path)
    
    if not text:
        return {
            "status": "error",
            "error": "No text extracted",
            "cheque_data": {
                "ifsc_code": "0",
                "account_number": "0",
                "payee_name": "0"
            }
        }
    
    print("\n📝 Extracted Text Preview:")
    print("-" * 60)
    print(text[:300] + "..." if len(text) > 300 else text)
    print("-" * 60)
    
    # Extract data
    cheque_data = ChequeExtractor.extract(text)
    
    result = {
        "status": "success",
        "cheque_data": cheque_data
    }
    
    print("\n" + "="*60)
    print("📊 FINAL RESULT")
    print("="*60)
    print(json.dumps(result, indent=2))
    
    return result


def extract_pan(image_path: str) -> Dict:
    """Complete PAN extraction pipeline"""
    print("\n" + "="*60)
    print("🆔 PAN CARD EXTRACTION")
    print("="*60)
    
    # Initialize OCR
    ocr = EasyOCRExtractor()
    
    # Extract text
    text = ocr.extract_text(image_path)
    
    if not text:
        return {
            "status": "error",
            "error": "No text extracted",
            "pan_data": {
                "permanent_account_number": "0",
                "name": "0",
                "date_of_incorporation": "0"
            }
        }
    
    print("\n📝 Extracted Text Preview:")
    print("-" * 60)
    print(text[:300] + "..." if len(text) > 300 else text)
    print("-" * 60)
    
    # Extract data
    pan_data = PANExtractor.extract(text)
    
    result = {
        "status": "success",
        "pan_data": pan_data
    }
    
    print("\n" + "="*60)
    print("📊 FINAL RESULT")
    print("="*60)
    print(json.dumps(result, indent=2))
    
    return result


# Example usage
if __name__ == "__main__":
    # Test Cheque
    #cheque_result = extract_cheque(r"data/cheque.jpg")
    
    # Test PAN
    pan_result = extract_pan(r"data/debug_tesseract_pan.png")