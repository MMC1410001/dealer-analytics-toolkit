# import re
# import json
# import io
# from typing import Dict, List, Optional, Union
# from pathlib import Path
# import PyPDF2
# from PIL import Image
# import pytesseract
# from google import genai
# from google.genai import types
# from PIL import ImageEnhance
# from pdf2image import convert_from_path
# from dotenv import load_dotenv
# import os
# import tempfile

# # Load environment variables from .env file
# load_dotenv()

# pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

# # Get API key from environment
# api_key = os.getenv('GEMINI_API_KEY')

# # Initialize Gemini 2.0 Flash
# client = genai.Client(api_key=api_key)

# class DocumentClassifier:
#     """Rule-based document type detection"""
    
#     @staticmethod
#     def classify(text: str) -> Optional[str]:
#         """
#         Classify document based on keywords and patterns in first page text
#         Returns: document type or None
#         """
#         text_lower = text.lower()
#         text_upper = text.upper()
        
#         # IMPORTANT: Check in order of specificity (most specific first)
        
#         # 1. Certificate of Incorporation (CHECK FIRST - it contains PAN too!)
#         if 'certificate of incorporation' in text_lower or 'registrar of companies' in text_lower:
#             if 'cin' in text_lower or 'corporate identity number' in text_lower or \
#                'companies act' in text_lower or 'ministry of corporate affairs' in text_lower:
#                 return 'incorporation'
        
#         # 2. GST Certificate detection
#         if ('gstin' in text_lower or 'goods and services tax' in text_lower or   # gst kinda sus might not always be present, gstin on 2nd page
#             'gst certificate' in text_lower or 'tax payer' in text_lower):
#             if re.search(r'\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d', text_upper) or \
#                re.search(r'\d{2}[A-Z]{3,5}\d{4}', text_upper):
#                 return 'gst'
        
#         # 3. Udyam Certificate detection
#         if ('udyam registration number' in text_lower or 'msme' in text_lower or 
#             'udyog aadhaar' in text_lower or 'ministry of micro' in text_lower):
#             return 'udyam'
        
#         # 4. Cheque detection - Universal parameters only
#         # Cheques have specific features regardless of bank
#         has_micr_pattern = re.search(r'\d{9}', text)  # 9-digit MICR code
#         has_ifsc = re.search(r'[A-Z]{4}0[A-Z0-9]{6}', text_upper)  # Standard IFSC: 4 letters + 0 + 6 alphanumeric
#         has_pay_to = 'pay to' in text_lower or 'pay' in text_lower
#         has_rupees = 'rupees' in text_lower or 'rs.' in text_lower or 'rs ' in text_lower
        
#         # Cheque needs at least 2 of these universal features
#         cheque_indicators = sum([
#             bool(has_micr_pattern),
#             bool(has_ifsc),
#             bool(has_pay_to),
#             bool(has_rupees)
#         ])
        
#         if cheque_indicators >= 2:
#             return 'cheque'
        
#         # 5. PAN Card detection (CHECK LAST - it appears in incorporation too!)
#         if ('permanent account number' in text_lower or 'income tax' in text_lower or 
#             'pan card' in text_lower):
#             if re.search(r'[A-Z]{3,5}\d{4}[A-Z]', text_upper):
#                 return 'pan'
        
#         return None


# class TextExtractor:
#     """Extract text from PDF and images"""
    
#     @staticmethod
#     def extract_from_pdf(file_path: str, max_pages: int = 3) -> str:
#         """Extract text from PDF using PyPDF2, fallback to OCR if needed"""
#         text = ""
        
#         try:
#             with open(file_path, 'rb') as file:
#                 pdf_reader = PyPDF2.PdfReader(file)
#                 num_pages = min(len(pdf_reader.pages), max_pages)
                
#                 for page_num in range(num_pages):
#                     page = pdf_reader.pages[page_num]
#                     page_text = page.extract_text()
                    
#                     # If text extraction yields little/no text, it's likely image-based PDF
#                     if len(page_text.strip()) < 50:
#                         # Convert PDF page to image and OCR
#                         page_text = TextExtractor._ocr_pdf_page(file_path, page_num)
                    
#                     text += page_text + "\n"
        
#         except Exception as e:
#             print(f"Error extracting PDF text: {e}")
#             # Fallback to full OCR
#             text = TextExtractor._ocr_pdf_page(file_path, 0)
        
#         return text
    
#     @staticmethod
#     def extract_first_page(file_path: str) -> str:
#         """Extract text from first page only for classification"""
#         file_ext = Path(file_path).suffix.lower()
        
#         if file_ext == '.pdf':
#             try:
#                 with open(file_path, 'rb') as file:
#                     pdf_reader = PyPDF2.PdfReader(file)
#                     if len(pdf_reader.pages) > 0:
#                         page = pdf_reader.pages[0]
#                         page_text = page.extract_text()
                        
#                         # If text extraction yields little/no text, use OCR
#                         if len(page_text.strip()) < 50:
#                             page_text = TextExtractor._ocr_pdf_page(file_path, 0)
                        
#                         return page_text
#             except Exception as e:
#                 print(f"Error extracting first page from PDF: {e}")
#                 return TextExtractor._ocr_pdf_page(file_path, 0)
        
#         elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
#             # For images, there's only one "page"
#             return TextExtractor.extract_from_image(file_path)
        
#         return ""
    
#     @staticmethod
#     def _ocr_pdf_page(pdf_path: str, page_num: int) -> str:
#         """OCR a specific PDF page (requires pdf2image library)"""
#         images = None
#         try:
#             images = convert_from_path(pdf_path, first_page=page_num+1, last_page=page_num+1)
#             if images:
#                 text = pytesseract.image_to_string(images[0])
#                 return text
#         except Exception as e:
#             print(f"Error in OCR of PDF page: {e}")
#             return ""
#         finally:
#             # Clean up image objects
#             if images:
#                 for img in images:
#                     img.close()
    

#     @staticmethod
#     def extract_from_image(file_path: str) -> str:
#         """Extract text from image using Tesseract OCR"""
#         image = None  # Initialize
#         try:
#             #print(f"[OCR] Processing image: {file_path}")      #   #########
#             image = Image.open(file_path)
        
#             # Apply preprocessing for ALL images
#             # enhancer = ImageEnhance.Contrast(image)
#             # enhanced_image = enhancer.enhance(2)
#             # text = pytesseract.image_to_string(enhanced_image, config='--psm 6')
#             text = pytesseract.image_to_string(image)

#             #print(f"[OCR] Extracted text:\n{text}\n{'='*50}")      #################
        
#             return text
#         except Exception as e:
#             print(f"Error extracting image text: {e}")
#             return ""
#         finally:
#             # Explicitly close image to free memory
#             if image is not None:
#                 image.close()
    
#     @staticmethod
#     def extract_text(file_path: str) -> str:
#         """Main method to extract text based on file type"""
#         file_ext = Path(file_path).suffix.lower()
        
#         if file_ext == '.pdf':
#             return TextExtractor.extract_from_pdf(file_path)
#         elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
#             return TextExtractor.extract_from_image(file_path)
#         else:
#             raise ValueError(f"Unsupported file type: {file_ext}")


# class DocumentExtractor:
#     """Extract structured data from documents using Gemini LLM"""
    
#     # Prompts for each document type
#     PROMPTS = {
#         'gst': """
# Analyze the GST certificate and extract the following information.

# Look for these fields in the document:
# - Registration Number: 15-character GSTIN (format: 99AAAAA9999A9Z9)
# - Legal Name: Official business name
# - Address: Principal place of business
#   * Remove line breaks and extra spaces
# - Validity Dates: From and To dates
# - Registration Type: Type of GST registration
# - Authorized Person: Name and designation
# - Jurisdictional Office: GST office details
# - Issue Date: Certificate issue date
# - Directors/KMP: All managing directors and key managerial personnel listed

# Extract dates in DD/MM/YYYY format.
# If "validity to" shows "Not Applicable" or similar text, keep that exact text.
# For directors_and_kmp, return as list where each item is "Name - Designation - Resident of State" format.

# If any field is not found, return 0 for that field.
# DO NOT guess or infer values that are not clearly written in the document.
# DO NOT include any \n characters or excessive spaces in the output.

# Document Text:
# {text}

# Return ONLY this JSON (no markdown, no explanation):
# {{
#   "registration_number": "",
#   "legal_name": "",
#   "address_of_principal_place": "",
#   "validity_from": "",
#   "validity_to": "",
#   "type_of_registration": "",
#   "name": "",
#   "designation": "",
#   "jurisdictional_office": "",
#   "date_of_issue": "",
#   "directors_and_kmp": []
# }}
# """,
        
#         'udyam': """
# Analyze the Udyam certificate and extract the following information.

# Look for these fields in the document:
# - Udyam Registration Number: Format UDYAM-XX-00-0000000 (e.g., UDYAM-MH-12-1234567)
# - Enterprise Name: Official name
# - Major Activity: Primary business activity
# - Office Address: Complete address including Flat/Door/Block,Name of Premises/Building, Village/Town, Block, Road/Street/Lane, City, State, District and PIN code (exclude mobile and email)
#   * Combine all address components into ONE clean string
#   * Remove line breaks and extra spaces
#   * Extract ONLY the values, NOT the labels such as ("Flat/Door/Block No.", "Name of Premises/Building",etc)
#   * Keep only actual address components separated by commas
# - Mobile Number: Contact number
# - Email: Contact email
# - Incorporation Date: When enterprise was incorporated/registered
# - Udyam Registration Date: When Udyam registration was done

# Extract dates in DD/MM/YYYY format.

# If any field is not found, return 0 for that field.
# DO NOT guess or infer values that are not clearly written in the document.
# DO NOT include any \n characters or excessive spaces in the output.

# Document Text:
# {text}

# Return ONLY this JSON (no markdown, no explanation):
# {{
#   "udyam_registration_number": "",
#   "name_of_enterprise": "",
#   "major_activity": "",
#   "office_address": "",
#   "mobile_no": "",
#   "email_id": "",
#   "date_of_incorporation": "",
#   "date_of_udyam_registration": ""
# }}
# """,
        
#         'pan': """
# Analyze the PAN card and extract the following information.

# Look for these fields in the document:
# - Permanent Account Number: 10-character PAN (format: AAAAA9999A, e.g., ABCDE1234F)
# - Name: Name on PAN card
# - Date of Incorporation/Formation: When entity was formed

# Extract date in DD/MM/YYYY format.

# If any field is not found, return 0 for that field.
# DO NOT guess or infer values that are not clearly written in the document.

# Document Text:
# {text}

# Return ONLY this JSON (no markdown, no explanation):
# {{
#   "permanent_account_number": "",
#   "name": "",
#   "date_of_incorporation": ""
# }}
# """,
        
#         'cheque': """
# Analyze the cheque image carefully and extract the following information.

# Look for these TWO separate fields:

# 1. Account Number: 
#    - Look for "A/c No." or "Account No." or "Account Number" label in the cheque body
#    - This is a long number sequence (typically 9-18 digits)
#    - Usually printed in the middle-left area of the cheque

# 2. MICR Code:
#    - Look for the MICR LINE at the VERY BOTTOM of the document
#    - This is a row of numbers printed in special MICR font
#    - Example MICR line: "123456 400240010 00075411"
#    - The MICR code is exactly 9 digits (usually the MIDDLE number in the MICR line)
#    - Common format: starts with 4, 6, or other bank codes

# IMPORTANT: 
# - Account number and MICR code are in DIFFERENT locations on the cheque
# - Only extract the 9-digit MICR code from the bottom MICR line
# - If you cannot find either field clearly, return 0 for that field

# If any field is not found, return 0 for that field.
# DO NOT guess or infer values that are not clearly visible in the document.

# Return ONLY this JSON (no markdown, no explanation):
# {{
#   "account_number": "",
#   "micr_code": ""
# }}
# """,
        
#         'incorporation': """
# Analyze the Certificate of Incorporation and extract the following information.

# Look for these fields in the document:
# - Incorporation Date: Written in words (e.g., "Thirteenth day of May Two thousand eighteen")
#   CONVERT this to DD/MM/YYYY format
#   Example: "Thirteenth day of May Two thousand eighteen" → 13/05/2018
#   Example: "Twenty First day of March Two thousand twenty" → 21/03/2020
#   If conversion is unclear or date format is ambiguous, return 0
# - Corporate Identity Number (CIN): Company's CIN (format: U12345MH2018PTC123456)
# - PAN: Company's PAN (10 characters, format: AAAAA9999A)
# - TAN: Company's TAN (10 characters, format: AAAA99999A)

# If any field is not found, return 0 for that field.
# DO NOT guess or infer values that are not clearly written in the document.

# Document Text:
# {text}

# Return ONLY this JSON (no markdown, no explanation):
# {{
#   "date_of_incorporation": "",
#   "corporate_identity_number": "",
#   "pan": "",
#   "tan": ""
# }}
# """
#     }
    
#     @staticmethod
#     def extract_data(text: str, doc_type: str) -> Dict:
#         """Extract structured data using Gemini LLM"""
        
#         if doc_type not in DocumentExtractor.PROMPTS:
#             return {"error": f"Unknown document type: {doc_type}"}
        
#         prompt = DocumentExtractor.PROMPTS[doc_type].format(text=text)
        
#         try:
#             response = client.models.generate_content(
#             model='gemini-2.0-flash',
#             contents=prompt,
#             config=types.GenerateContentConfig(
#                 temperature=0.1,
#                 max_output_tokens=7000
#             )
#             )
#             result_text = response.text.strip()
            
#             # Remove markdown code blocks if present
#             result_text = re.sub(r'```json\s*', '', result_text)
#             result_text = re.sub(r'```\s*', '', result_text)
#             result_text = result_text.strip()
            
#             # Find JSON object in the response (sometimes LLM adds extra text)
#             # Look for first { and last }
#             start_idx = result_text.find('{')
#             end_idx = result_text.rfind('}')
            
#             if start_idx != -1 and end_idx != -1:
#                 result_text = result_text[start_idx:end_idx+1]
            
#             # Parse JSON
#             extracted_data = json.loads(result_text)
#             return extracted_data
        
#         except json.JSONDecodeError as e:
#             print(f"JSON parsing error: {e}")
#             print(f"Raw response text:\n{response.text}")
#             print(f"Cleaned text:\n{result_text}")
#             return {"error": f"Failed to parse JSON response from LLM: {str(e)}"}
#         except Exception as e:
#             print(f"LLM extraction error: {e}")
#             return {"error": str(e)}
    
#     @staticmethod
#     def extract_data_from_image(file_path: str, doc_type: str) -> Dict:
#         """Extract structured data using Gemini Vision API (for cheques)"""
        
#         if doc_type not in DocumentExtractor.PROMPTS:
#             return {"error": f"Unknown document type: {doc_type}"}
        
#         try:
#             # Determine if it's a PDF or image
#             file_ext = Path(file_path).suffix.lower()
            
#             # Determine mime type
#             mime_type_map = {
#                 '.jpg': 'image/jpeg',
#                 '.jpeg': 'image/jpeg',
#                 '.png': 'image/png',
#                 '.pdf': 'image/png',  # We convert PDF to PNG
#                 '.tiff': 'image/tiff',
#                 '.bmp': 'image/bmp'
#             }
            
#             mime_type = mime_type_map.get(file_ext, 'image/jpeg')
            
#             if file_ext == '.pdf':
#                 # Convert first page of PDF to image
#                 images = convert_from_path(file_path, first_page=1, last_page=1)
#                 if not images:
#                     return {"error": "Failed to convert PDF to image"}
                
#                 # Save to temporary bytes buffer as PNG
#                 img_byte_arr = io.BytesIO()
#                 images[0].save(img_byte_arr, format='PNG')
#                 img_byte_arr.seek(0)
#                 mime_type = 'image/png'
                
#                 # Clean up
#                 for img in images:
#                     img.close()
#             else:
#                 # Read image file directly
#                 with open(file_path, 'rb') as f:
#                     img_byte_arr = io.BytesIO(f.read())
            
#             # Upload image to Gemini directly using file parameter
#             if file_ext == '.pdf':
#                 # For PDF, we need to save the converted image to a temporary file
#                 temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.png')
#                 temp_file.write(img_byte_arr.getvalue())
#                 temp_file.close()
#                 uploaded_file = client.files.upload(file=temp_file.name)
#                 # Clean up temp file after upload
#                 os.remove(temp_file.name)
#             else:
#                 # For images, upload directly using the original file path
#                 uploaded_file = client.files.upload(file=file_path)
            
#             # Get prompt for the document type
#             prompt = DocumentExtractor.PROMPTS[doc_type]
            
#             # Call Gemini with image
#             response = client.models.generate_content(
#                 model='gemini-2.0-flash',
#                 contents=[
#                     types.Part.from_uri(
#                         file_uri=uploaded_file.uri,
#                         mime_type=uploaded_file.mime_type
#                     ),
#                     prompt
#                 ],
#                 config=types.GenerateContentConfig(
#                     temperature=0.1,
#                     max_output_tokens=7000
#                 )
#             )
            
#             # Delete the uploaded file
#             client.files.delete(name=uploaded_file.name)
            
#             result_text = response.text.strip()
            
#             # Remove markdown code blocks if present
#             result_text = re.sub(r'```json\s*', '', result_text)
#             result_text = re.sub(r'```\s*', '', result_text)
#             result_text = result_text.strip()
            
#             # Find JSON object in the response
#             start_idx = result_text.find('{')
#             end_idx = result_text.rfind('}')
            
#             if start_idx != -1 and end_idx != -1:
#                 result_text = result_text[start_idx:end_idx+1]
            
#             # Parse JSON
#             extracted_data = json.loads(result_text)
#             return extracted_data
        
#         except json.JSONDecodeError as e:
#             print(f"JSON parsing error: {e}")
#             print(f"Raw response text:\n{response.text}")
#             print(f"Cleaned text:\n{result_text}")
#             return {"error": f"Failed to parse JSON response from LLM: {str(e)}"}
#         except Exception as e:
#             print(f"Vision API extraction error: {e}")
#             return {"error": str(e)}


# class DocumentProcessor:
#     """Main processor to handle document extraction pipeline"""
    
#     def __init__(self):
#         self.classifier = DocumentClassifier()
#         self.text_extractor = TextExtractor()
#         self.data_extractor = DocumentExtractor()
    
#     def process_document(self, file_path: str) -> Dict:
#         """
#         Complete pipeline: extract text -> classify -> extract data
        
#         Args:
#             file_path: Path to document file
            
#         Returns:
#             Dictionary with document_type and extracted_data
#         """
#         result = {
#             "file_path": file_path,
#             "document_type": None,
#             "extracted_data": None,
#             "status": "success",
#             "error": None
#         }
        
#         try:
#             # Step 1: Extract first page for classification
#             #print(f"Extracting first page for classification: {file_path}")     #   ############
#             first_page_text = self.text_extractor.extract_first_page(file_path)
            
#             if not first_page_text or len(first_page_text.strip()) < 20:
#                 result["status"] = "error"
#                 result["error"] = "Unable to extract sufficient text from document"
#                 return result
            
#             # Step 2: Classify document (using only first page)
#             doc_type = self.classifier.classify(first_page_text)
            
#             if not doc_type:
#                 # Return JSON with document_type as "unclassified"
#                 result["document_type"] = "unclassified"
#                 result["status"] = "unclassified"
#                 result["error"] = "Document type not recognized. Supported types: GST, PAN, Udyam, Cheque, Incorporation Certificate"
#                 return result
            
#             result["document_type"] = doc_type
#             #print(f"Classified as: {doc_type}")           #   #################
            
#             # Step 3: For cheques, use vision API; for others, use text extraction
#             if doc_type == 'cheque':
#                 #print(f"Using Vision API for cheque extraction...")
#                 extracted_data = self.data_extractor.extract_data_from_image(file_path, doc_type)
#             else:
#                 # Extract full text (up to 3 pages) for data extraction
#                 #print(f"Extracting full document text...")         # ###############  
#                 text = self.text_extractor.extract_text(file_path)
                
#                 # Step 4: Extract structured data
#                 #print(f"Extracting data using LLM...")           #     #############
#                 #print(f"[DEBUG] Full text being sent to LLM:\n{text}\n{'='*50}")  ################
#                 extracted_data = self.data_extractor.extract_data(text, doc_type)
            
#             if "error" in extracted_data:
#                 result["status"] = "error"
#                 result["error"] = extracted_data["error"]
#             else:
#                 result["extracted_data"] = extracted_data
#                 result["status"] = "classified"
            
#         except Exception as e:
#             result["status"] = "error"
#             result["error"] = str(e)
#             print(f"Processing error: {e}")
        
#         return result
    
#     def process_multiple_documents(self, file_paths: List[str]) -> List[Dict]:
#         """Process multiple documents"""
#         results = []
#         for file_path in file_paths:
#             result = self.process_document(file_path)
#             results.append(result)
#         return results


# # Example usage
# if __name__ == "__main__":
#     # Initialize processor
#     processor = DocumentProcessor()
    
#     # # Single document processing
#     # result = processor.process_document("data/PAN-Business.jpg")          
#     # print(json.dumps(result, indent=2))
    
#     # Multiple documents processing
#     documents = [
#         # "data/Acmetech GST Certificate.pdf",
#         # "data/PAN-Business.jpg",
#         # "data/Udyam Certificate.pdf",
#         # "data/cheque.jpg",
#         # "data/1.pdf",
#         # #"data/Male_Female Married - Will.docx.pdf",
#         # # "data/Output format.xlsx"
#     ]
    
#     results = processor.process_multiple_documents(documents)
    
#     # Print results
#     for result in results:
#         print(json.dumps(result, indent=2))

###############################################33333

import re
import json
from typing import Dict, List, Optional
from pathlib import Path
import PyPDF2
from PIL import Image
import pytesseract
from pdf2image import convert_from_path
from dotenv import load_dotenv
import os
from datetime import datetime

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
            'udyog aadhaar' in text_lower or 'ministry of micro' in text_lower):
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
    """Extract text from PDF and images"""
    
    @staticmethod
    def extract_from_pdf(file_path: str, max_pages: int = 4) -> str:
        """Extract text from PDF using PyPDF2, fallback to OCR if needed"""
        text = ""
        
        try:
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                num_pages = min(len(pdf_reader.pages), max_pages)
                
                for page_num in range(num_pages):
                    page = pdf_reader.pages[page_num]
                    page_text = page.extract_text()
                    
                    # If text extraction yields little/no text, it's likely image-based PDF
                    if len(page_text.strip()) < 50:
                        page_text = TextExtractor._ocr_pdf_page(file_path, page_num)
                    
                    text += page_text + "\n"
        
        except Exception as e:
            print(f"Error extracting PDF text: {e}")
            text = TextExtractor._ocr_pdf_page(file_path, 0)
        
        return text
    
    @staticmethod
    def extract_two_page(file_path: str) -> str:
        """Extract text from first 2 pages for classification"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            try:
                text = ""
                with open(file_path, 'rb') as file:
                    pdf_reader = PyPDF2.PdfReader(file)
                    num_pages = min(len(pdf_reader.pages), 2)  # Extract first 2 pages
                    
                    for page_num in range(num_pages):
                        page = pdf_reader.pages[page_num]
                        page_text = page.extract_text()
                        
                        if len(page_text.strip()) < 50:
                            page_text = TextExtractor._ocr_pdf_page(file_path, page_num)
                        
                        text += page_text + "\n"
                print(f"pypdf text:{text}")                        ###############
                return text
            except Exception as e:
                print(f"Error extracting first 2 pages from PDF: {e}")
                return TextExtractor._ocr_pdf_page(file_path, 0)
        
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            return TextExtractor.extract_from_image(file_path)
        
        return ""
    
    @staticmethod
    def _ocr_pdf_page(pdf_path: str, page_num: int) -> str:
        """OCR a specific PDF page"""
        images = None
        try:
            images = convert_from_path(pdf_path, first_page=page_num+1, last_page=page_num+1)
            if images:
                text = pytesseract.image_to_string(images[0])
                print(f"ocr text:{text}")                        ###############
                return text
        except Exception as e:
            print(f"Error in OCR of PDF page: {e}")
            return ""
        finally:
            if images:
                for img in images:
                    img.close()
    
    @staticmethod
    def extract_from_image(file_path: str) -> str:
        """Extract text from image using Tesseract OCR"""
        image = None
        try:
            image = Image.open(file_path)
            text = pytesseract.image_to_string(image)
            return text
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
        # Remove extra whitespace and newlines
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    
    @staticmethod
    def extract_cheque_data(text: str) -> Dict:
        """Extract data from cheque using regex"""
        data = {
            "ifsc_code": "0",
            "account_number": "0",
            "name": "0"
        }
        
        text_upper = text.upper()
        
        # Extract IFSC Code (Standard format: 4 letters + 0 + 6 alphanumeric)
        ifsc_pattern = r'\b([A-Z]{4}0[A-Z0-9]{6})\b'
        ifsc_match = re.search(ifsc_pattern, text_upper)
        if ifsc_match:
            data["ifsc_code"] = ifsc_match.group(1)
        
        # Extract Account Number (look for patterns near "A/c", "Account", "A/C No")
        # Try multiple patterns
        ac_patterns = [
            r'A/?C\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'ACCOUNT\s*(?:NO\.?|NUMBER)?\s*:?\s*(\d{9,18})',
            r'(?:A/C|ACCOUNT)\s+(\d{9,18})',
            r'\b(\d{11,18})\b'  # Fallback: any long number sequence
        ]
        
        for pattern in ac_patterns:
            ac_match = re.search(pattern, text_upper)
            if ac_match:
                account_num = ac_match.group(1)
                # Verify it's not IFSC or MICR (9 digits)
                if len(account_num) >= 10:
                    data["account_number"] = account_num
                    break
        
        # Extract Name (look for "PAY" line or name patterns)
        # Common patterns: "PAY <NAME>" or name after "PAY TO THE ORDER OF"
        name_patterns = [
            r'PAY\s+TO\s+THE\s+ORDER\s+OF\s+([A-Z\s\.]+?)(?:\s+OR|\s+BEARER|\s*\n|\s+RS|\s+RUPEES)',
            r'PAY\s+([A-Z\s\.]+?)(?:\s+OR|\s+BEARER|\s*\n|\s+RS|\s+RUPEES)',
            r'(?:PAY|PAYEE)\s*:?\s*([A-Z][A-Z\s\.]{3,40}?)(?:\s+OR|\s*\n|\s+RS)'
        ]
        
        for pattern in name_patterns:
            name_match = re.search(pattern, text_upper)
            if name_match:
                name = name_match.group(1).strip()
                # Clean up name
                name = re.sub(r'\s+', ' ', name)
                if len(name) > 2 and not name.isdigit():
                    data["name"] = name
                    break
        
        return data
    
    @staticmethod
    def extract_pan_data(text: str) -> Dict:
        """Extract data from PAN card using regex"""
        data = {
            "permanent_account_number": "0",
            "name": "0",
            "date_of_incorporation": "0"
        }
        
        text_upper = text.upper()
        text_clean = RegexExtractor.clean_text(text)
        
        # Extract PAN (10 characters: 5 letters + 4 digits + 1 letter)
        pan_pattern = r'\b([A-Z]{5}[0-9]{4}[A-Z])\b'
        pan_match = re.search(pan_pattern, text_upper)
        if pan_match:
            data["permanent_account_number"] = pan_match.group(1)
        
        # Extract Name (usually appears after "Name" label or before "Father's Name")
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
        
        # Extract Date of Incorporation/Formation
        # Look for various date formats
        # date_patterns = [
        #     r'(?:DATE\s+OF\s+INCORPORATION|INCORPORATION\s+DATE|DATE\s+OF\s+FORMATION)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
        #     r'(?:DATE\s+OF\s+INCORPORATION|INCORPORATION\s+DATE)\s*:?\s*(\d{2}\s+[A-Z]{3}\s+\d{4})',
        #     r'(?:INCORPORATION|FORMATION).*?(\d{2}[/-]\d{2}[/-]\d{4})',
        # ]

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
                # Normalize date format to DD/MM/YYYY
                data["date_of_incorporation"] = RegexExtractor.normalize_date(date_str)
                break
        
        return data
    
    @staticmethod
    def extract_incorporation_data(text: str) -> Dict:
        """Extract data from Certificate of Incorporation using regex"""
        data = {
            "name_of_vendor": "0",
            "date_of_incorporation": "0"
        }
        
        text_upper = text.upper()
        text_original = text
        
        # Extract Company Name (usually after "Name of Company" or before "CIN")
        name_patterns = [
            r'(?:NAME\s+OF\s+COMPANY|COMPANY\s+NAME)\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100}?)(?:\s+CIN|\s+CORPORATE|\s+LIMITED|\s+PRIVATE|\n)',
            r'HEREBY\s+CERTIFY\s+THAT\s+([A-Z][A-Z\s\.\,\&\-]{3,100}?)\s+(?:IS|HAS\s+BEEN)',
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
        
        # Extract Date of Incorporation
        # Look for date written in words (e.g., "Thirteenth day of May Two thousand eighteen")
        word_date_pattern = r'(\w+)\s+DAY\s+OF\s+(\w+)\s+((?:ONE|TWO)\s+THOUSAND\s+(?:AND\s+)?[\w\s]+)'
        word_match = re.search(word_date_pattern, text_upper)
        
        if word_match:
            day_word = word_match.group(1)
            month_word = word_match.group(2)
            year_word = word_match.group(3)
            
            # Convert to date
            date_str = RegexExtractor.convert_word_date_to_numeric(day_word, month_word, year_word)
            if date_str and date_str != "0":
                data["date_of_incorporation"] = date_str
        else:
            # Fallback: look for numeric dates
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
        """Extract data from GST certificate using regex"""
        data = {
            "legal_name": "0",
            "trade_name": "0",
            "registration_number": "0",
            "validity_from": "0",
            "validity_to": "0"
        }
        
        text_upper = text.upper()
        text_clean = RegexExtractor.clean_text(text)
        
        # # Extract GSTIN (15 characters: 2 digits + 5 letters + 4 digits + 1 letter + 1 digit + 1 letter + 1 digit)
        # gstin_pattern = r'\b(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d)\b'
        # gstin_match = re.search(gstin_pattern, text_upper)
        # if gstin_match:
        #     data["registration_number"] = gstin_match.group(1)

        # IMPROVED GSTIN extraction - handle variations
        gstin_patterns = [
            # PRIMARY: Registration Number (as shown in document)
            r'(?:REGISTRATION\s+NUMBER|REG\s*\.?\s*NUMBER)\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d)',
            # FALLBACK: GSTIN variations
            r'GSTIN\s*:?\s*(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d)',
            r'(?:GSTIN|GST\s+NO)\s*:?\s*(\d{2}[A-Z]{3,5}\d{4}[A-Z]?\d?[A-Z]?\d?)',  # Partial
            # LAST RESORT: Any 15-digit GSTIN pattern
            r'\b(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d)\b',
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
        
        # Extract Trade Name (if present)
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
        
        # Extract Validity Dates (From and To)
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
        """Extract data from Udyam certificate using regex"""
        data = {
            "udyam_registration_number": "0",
            "name_of_enterprise": "0",
            "date_of_udyam_registration": "0"
        }
        
        text_upper = text.upper()
        
        # # Extract Udyam Registration Number (Format: UDYAM-XX-00-0000000)
        # udyam_pattern = r'(UDYAM-[A-Z]{2}-\d{2}-\d{7})'
        # udyam_match = re.search(udyam_pattern, text_upper)
        # if udyam_match:
        #     data["udyam_registration_number"] = udyam_match.group(1)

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
        
        # # Extract Name of Enterprise
        # name_patterns = [
        #     r'(?:NAME\s+OF\s+ENTERPRISE|ENTERPRISE\s+NAME)\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100}?)(?:\s+TYPE|\s+MAJOR|\s+ADDRESS|\n)',
        #     r'ENTERPRISE\s+NAME\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100})',
        #     r'NAME\s*:?\s*([A-Z][A-Z\s\.\,\&\-]{3,100}?)(?:\s+TYPE|\s+ACTIVITY)',
        # ]
        
        # for pattern in name_patterns:
        #     name_match = re.search(pattern, text_upper)
        #     if name_match:
        #         name = name_match.group(1).strip()
        #         name = re.sub(r'\s+', ' ', name)
        #         if len(name) > 3:
        #             data["name_of_enterprise"] = name
        #             break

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
        
        # Extract Date of Udyam Registration
        date_patterns = [
            r'(?:DATE\s+OF\s+UDYAM\s+REGISTRATION|UDYAM\s+REGISTRATION\s+DATE|REGISTRATION\s+DATE)\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'REGISTERED\s+ON\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
            r'DATE\s+OF\s+REGISTRATION\s*:?\s*(\d{2}[/-]\d{2}[/-]\d{4})',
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
            # Try different date formats
            formats = ['%d/%m/%Y', '%d-%m-%Y', '%d %m %Y', '%d%m%Y']
            
            for fmt in formats:
                try:
                    dt = datetime.strptime(date_str.replace('-', '/').replace(' ', '/'), fmt)
                    return dt.strftime('%d/%m/%Y')
                except:
                    continue
            
            # If no format matches, return as is
            return date_str
        except:
            return date_str
    
    @staticmethod
    def convert_word_date_to_numeric(day_word: str, month_word: str, year_word: str) -> str:
        """Convert date written in words to DD/MM/YYYY format"""
        try:
            # Day conversion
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
            
            # Month conversion
            month_map = {
                'JANUARY': 1, 'FEBRUARY': 2, 'MARCH': 3, 'APRIL': 4, 'MAY': 5, 'JUNE': 6,
                'JULY': 7, 'AUGUST': 8, 'SEPTEMBER': 9, 'OCTOBER': 10, 'NOVEMBER': 11, 'DECEMBER': 12
            }
            
            # Year conversion (handle "TWO THOUSAND EIGHTEEN" format)
            year_text = year_word.upper()
            year = 0
            
            if 'TWO THOUSAND' in year_text:
                year = 2000
                remaining = year_text.replace('TWO THOUSAND', '').replace('AND', '').strip()
                
                ones_map = {
                    'ONE': 1, 'TWO': 2, 'THREE': 3, 'FOUR': 4, 'FIVE': 5,
                    'SIX': 6, 'SEVEN': 7, 'EIGHT': 8, 'NINE': 9, 'TEN': 10,
                    'ELEVEN': 11, 'TWELVE': 12, 'THIRTEEN': 13, 'FOURTEEN': 14,
                    'FIFTEEN': 15, 'SIXTEEN': 16, 'SEVENTEEN': 17, 'EIGHTEEN': 18,
                    'NINETEEN': 19, 'TWENTY': 20
                }
                
                for word, num in ones_map.items():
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
            
            # Step 2: Classify document (using only first page)
            doc_type = self.classifier.classify(first_page_text)
            
            if not doc_type:
                result["document_type"] = "unclassified"
                result["status"] = "unclassified"
                result["error"] = "Document type not recognized. Supported types: GST, PAN, Udyam, Cheque, Incorporation Certificate"
                return result
            
            result["document_type"] = doc_type
            
            # Step 3: Extract full text (up to 4 pages) for data extraction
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
        # "data/Acmetech GST Certificate.pdf",
        "data/PAN-Business.jpg",
        # "data/Udyam Certificate.pdf",
        #"data/Acmetech Cancelled Cheque.jpg", 
        #"data/Acmetech Certificate of Incorporation.pdf",
        #"data/cheque.jpg",
        #"data/1.pdf",
        #"data/cheque_1.jpeg"
    ]
    
    results = processor.process_multiple_documents(documents)
    
    # Print results
    for result in results:
        print(json.dumps(result, indent=2))