import re
import json
import io
from typing import Dict, List, Optional
from pathlib import Path
import PyPDF2
from PIL import Image
import pytesseract
from google import genai
from google.genai import types
from pdf2image import convert_from_path
from dotenv import load_dotenv
import os
from rapidfuzz import fuzz

# Load environment variables
load_dotenv()

pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

# Get API key from environment
api_key = os.getenv('GEMINI_API_KEY')

# Initialize Gemini client
client = genai.Client(api_key=api_key)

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
        
        # 1. GST Certificate detection
        if ('gstin' in text_lower or 'goods and services tax' in text_lower or 
            'gst certificate' in text_lower or 'tax payer' in text_lower):
            if re.search(r'\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d', text_upper) or \
               re.search(r'\d{2}[A-Z]{3,5}\d{4}', text_upper):
                return 'gst'
        
        # 2. Udhyam Certificate detection
        if ('udyam registration number' in text_lower or 'msme' in text_lower or 
            'udyog aadhaar' in text_lower or 'ministry of micro' in text_lower):
            return 'udhyam'
        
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


class TextExtractor:
    """Extract text from PDF and images (first page only)"""
    
    @staticmethod
    def extract_from_pdf(file_path: str) -> str:
        """Extract text from first page of PDF using PyPDF2, fallback to OCR if needed"""
        text = ""
        
        try:
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                if len(pdf_reader.pages) > 0:
                    page = pdf_reader.pages[0]
                    page_text = page.extract_text()
                    
                    # If text extraction yields little/no text, use OCR
                    if len(page_text.strip()) < 50:
                        page_text = TextExtractor._ocr_pdf_page(file_path, 0)
                    
                    text = page_text
        
        except Exception as e:
            print(f"Error extracting PDF text: {e}")
            text = TextExtractor._ocr_pdf_page(file_path, 0)
        
        return text
    
    @staticmethod
    def _ocr_pdf_page(pdf_path: str, page_num: int) -> str:
        """OCR first page of PDF"""
        images = None
        try:
            images = convert_from_path(pdf_path, first_page=page_num+1, last_page=page_num+1)
            if images:
                text = pytesseract.image_to_string(images[0])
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
        """Main method to extract text from first page based on file type"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            return TextExtractor.extract_from_pdf(file_path)
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            return TextExtractor.extract_from_image(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_ext}")


class NameExtractor:
    """Extract business names from documents using Gemini"""
    
    # Prompts for each document type
    PROMPTS = {
        'gst': """
Analyze the GST certificate text and extract ONLY the Legal Name of the business.

Look for the field labeled "Legal Name" or "Legal Name of Business".
Return ONLY the business name, nothing else.

IMPORTANT - Text Quality Requirements:
- Ensure proper spacing (no double spaces between words)
- Do not split words across spaces (e.g., "PRIVATE" not "PRIV ATE")
- Fix common OCR errors (e.g., "LIM ITED" should be "LIMITED")
- Return clean, properly formatted name with single spaces between words

If the name is not found, return 0.

Document Text:
{text}

Return ONLY this JSON (no markdown, no explanation):
{{
  "gst_name": ""
}}
""",
        
        'udhyam': """
Analyze the Udyam certificate text and extract ONLY the Name of Enterprise.

Look for the field labeled "NAME OF ENTERPRISE" or "Name of Enterprise".

IMPORTANT:
- Remove any "M/S" or "M/s" prefix if present
- Return the clean business name only

IMPORTANT - Text Quality Requirements:
- Ensure proper spacing (no double spaces between words)
- Do not split words across spaces (e.g., "PRIVATE" not "PRIV ATE")
- Fix common OCR errors (e.g., "TECHN OLOGIES" should be "TECHNOLOGIES")
- Return clean, properly formatted name with single spaces between words

If the name is not found, return 0.

Document Text:
{text}

Return ONLY this JSON (no markdown, no explanation):
{{
  "udhyam_name": ""
}}
""",
        
        'pan': """
Analyze the PAN card text and extract ONLY the Name written on the PAN card.

Look for the name field on the PAN card (usually below "Permanent Account Number").

Return ONLY the name, nothing else.

IMPORTANT - Text Quality Requirements:
- Ensure proper spacing (no double spaces between words)
- Do not split words across spaces (e.g., "PRIVATE" not "PRIV ATE")
- Fix common OCR errors (e.g., "FOUND ATION" should be "FOUNDATION")
- Return clean, properly formatted name with single spaces between words

If the name is not found, return 0.

Document Text:
{text}

Return ONLY this JSON (no markdown, no explanation):
{{
  "pan_name": ""
}}
""",
        
        'cheque': """
Analyze the cheque image carefully and extract the Payee Name (the name after "Pay" or "Pay to").

Look for:
- The line that starts with "Pay" or "Pay to the order of"
- Extract the name written on that line
- This is usually in the upper portion of the cheque

IMPORTANT:
- Extract ONLY the payee name
- Do not include "Pay", "Pay to", "or bearer", "or order" text
- Return just the clean name

IMPORTANT - Text Quality Requirements:
- Ensure proper spacing (no double spaces between words)
- Do not split words across spaces (e.g., "PRIVATE" not "PRIV ATE")
- Read words carefully and completely
- Return clean, properly formatted name with single spaces between words

If the name is not clearly visible, return 0.

Return ONLY this JSON (no markdown, no explanation):
{{
  "cheque_name": ""
}}
"""
    }
    
    @staticmethod
    def extract_name_from_text(text: str, doc_type: str) -> Dict:
        """Extract name using Gemini with text input"""
        
        if doc_type not in NameExtractor.PROMPTS:
            return {"error": f"Unknown document type: {doc_type}"}
        
        prompt = NameExtractor.PROMPTS[doc_type].format(text=text)
        
        try:
            response = client.models.generate_content(
                model='gemini-2.0-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=500
                )
            )
            result_text = response.text.strip()
            
            # Remove markdown code blocks if present
            result_text = re.sub(r'```json\s*', '', result_text)
            result_text = re.sub(r'```\s*', '', result_text)
            result_text = result_text.strip()
            
            # Find JSON object
            start_idx = result_text.find('{')
            end_idx = result_text.rfind('}')
            
            if start_idx != -1 and end_idx != -1:
                result_text = result_text[start_idx:end_idx+1]
            
            # Parse JSON
            extracted_data = json.loads(result_text)
            return extracted_data
        
        except json.JSONDecodeError as e:
            print(f"JSON parsing error: {e}")
            return {"error": f"Failed to parse JSON response: {str(e)}"}
        except Exception as e:
            print(f"Name extraction error: {e}")
            return {"error": str(e)}
    
    @staticmethod
    def extract_name_from_image(file_path: str, doc_type: str) -> Dict:
        """Extract name using Gemini Vision API (for cheques)"""
        
        if doc_type not in NameExtractor.PROMPTS:
            return {"error": f"Unknown document type: {doc_type}"}
        
        try:
            file_ext = Path(file_path).suffix.lower()
            
            if file_ext == '.pdf':
                # Convert first page of PDF to image
                images = convert_from_path(file_path, first_page=1, last_page=1)
                if not images:
                    return {"error": "Failed to convert PDF to image"}
                
                # Save to temporary file
                import tempfile
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.png')
                images[0].save(temp_file.name, format='PNG')
                temp_file.close()
                
                uploaded_file = client.files.upload(file=temp_file.name)
                
                # Clean up
                for img in images:
                    img.close()
                os.remove(temp_file.name)
            else:
                # Upload image directly
                uploaded_file = client.files.upload(file=file_path)
            
            # Get prompt
            prompt = NameExtractor.PROMPTS[doc_type]
            
            # Call Gemini with image
            response = client.models.generate_content(
                model='gemini-2.0-flash',
                contents=[
                    types.Part.from_uri(
                        file_uri=uploaded_file.uri,
                        mime_type=uploaded_file.mime_type
                    ),
                    prompt
                ],
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=500,
                    response_mime_type='application/json'
                )
            )
            
            # Delete uploaded file
            client.files.delete(name=uploaded_file.name)
            
            result_text = response.text.strip()

            #print(f"[DEBUG] Raw Gemini response:\n{result_text}\n{'='*50}")                               ############################
            
            # # Remove markdown code blocks
            # result_text = re.sub(r'```json\s*', '', result_text)
            # result_text = re.sub(r'```\s*', '', result_text)
            # result_text = result_text.strip()
            
            # Find JSON object
            start_idx = result_text.find('{')
            end_idx = result_text.rfind('}')
            
            if start_idx != -1 and end_idx != -1:
                result_text = result_text[start_idx:end_idx+1]
            
            # Parse JSON
            extracted_data = json.loads(result_text)
            return extracted_data
        
        except json.JSONDecodeError as e:
            print(f"JSON parsing error: {e}")
            return {"error": f"Failed to parse JSON response: {str(e)}"}
        except Exception as e:
            print(f"Vision API extraction error: {e}")
            return {"error": str(e)}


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
        
        # Convert to lowercase
        name = name.lower().strip()
        
        # Remove M/S, M/s prefixes
        name = re.sub(r'^m/s\.?\s*', '', name)
        
        # Remove special characters but keep spaces
        name = re.sub(r'[^\w\s]', ' ', name)
        
        # Remove extra whitespace
        name = ' '.join(name.split())
        
        return name.strip()
    
    def calculate_similarity(self, name1: str, name2: str) -> Dict[str, float]:
        """Calculate fuzzy matching scores"""
        norm1 = self.normalize_name(name1)
        norm2 = self.normalize_name(name2)
        
        # Calculate fuzzy scores
        scores = {
            'simple_ratio': fuzz.ratio(norm1, norm2),
            'partial_ratio': fuzz.partial_ratio(norm1, norm2),
            'token_sort_ratio': fuzz.token_sort_ratio(norm1, norm2),
            'token_set_ratio': fuzz.token_set_ratio(norm1, norm2),
        }
        
        # Weighted average
        scores['weighted_average'] = (
            scores['simple_ratio'] * 0.50 +
            scores['token_sort_ratio'] * 0.30 +
            scores['token_set_ratio'] * 0.20
        )
        
        return scores
    
    def match_name(self, user_name: str, document_names: Dict[str, str]) -> Dict:
        """Match user-entered name against all document names"""
        results = {
            'user_name': user_name,
            'matches': {},
            'overall_match': False,
            'threshold': self.threshold
        }
        
        for doc_type, doc_name in document_names.items():
            # Handle classification failure
            if isinstance(doc_name, dict) and doc_name.get('classification_failed'):
                results['matches'][doc_type] = {
                    'document_name': None,
                    'classification_failed': True,
                    'error': 'Document type not recognized. Supported types: GST, PAN, Udhyam, Cheque',
                    'is_match': False
                }
                continue
            
            # Handle extraction failure
            if not doc_name or doc_name == "0":
                results['matches'][doc_type] = {
                    'document_name': None,
                    'error': 'Name not extracted from document',
                    'is_match': False
                }
                continue
            
            # Perform fuzzy matching
            scores = self.calculate_similarity(user_name, doc_name)
            best_score = scores['weighted_average']
            
            match_result = {
                'document_name': doc_name,
                'scores': scores,
                'best_score': round(best_score, 2),
                'is_match': best_score >= self.threshold,
                'confidence': self._get_confidence_level(best_score)
            }
            
            results['matches'][doc_type] = match_result
        
        # Overall assessment
        valid_matches = [m for m in results['matches'].values() if 'error' not in m and not m.get('classification_failed')]
        if valid_matches:
            match_count = sum(1 for m in valid_matches if m['is_match'])
            total_docs = len(valid_matches)
            
            results['overall_match'] = match_count == total_docs
            results['match_percentage'] = round((match_count / total_docs) * 100, 2)
        
        return results
    
    def _get_confidence_level(self, score: float) -> str:
        if score >= 95:
            return "Excellent Match"
        elif score >= 90:
            return "Very Good Match"
        elif score >= 85:
            return "Good Match"
        elif score >= 75:
            return "Moderate Match"
        elif score >= 60:
            return "Weak Match"
        else:
            return "Poor Match"
    
    def get_json_results(self, results: Dict) -> Dict:
        """Generate clean JSON output"""
        json_output = {
            'user_name': results['user_name'],
            'overall_status': 'PASS' if results['overall_match'] else 'FAIL',
            'overall_score': results.get('match_percentage', 0),
            'documents': {}
        }
        
        for doc_type, match in results['matches'].items():
            if 'error' in match:
                json_output['documents'][doc_type] = {
                    'status': 'ERROR',
                    'extracted_name': None,
                    'score': 0,
                    'error': match['error']
                }
            else:
                status = 'PASS' if match['is_match'] else 'FAIL'
                doc_info = {
                    'status': status,
                    'extracted_name': match['document_name'],
                    'score': match['best_score'],
                    'confidence': match['confidence']
                }
                
                if not match['is_match']:
                    doc_info['reason'] = f"Score {match['best_score']}% below threshold {self.threshold}%"
                
                json_output['documents'][doc_type] = doc_info
        
        return json_output


class DocumentVerificationSystem:
    """Main system to orchestrate document verification"""
    
    def __init__(self, threshold: int = 90):
        """
        Initialize verification system
        
        Args:
            threshold: Minimum matching score (default 90)
        """
        self.classifier = DocumentClassifier()
        self.text_extractor = TextExtractor()
        self.name_extractor = NameExtractor()
        self.matcher = NameMatcher(threshold=threshold)
    
    def verify_documents(self, user_name: str, document_paths: Dict[str, str], verbose: bool = True) -> Dict:
        """
        Main verification pipeline
        
        Args:
            user_name: Name entered by user
            document_paths: Dictionary of {doc_type: file_path}
            verbose: If True, print detailed logs. If False, suppress logs
        
        Returns:
            Verification results with match scores
        """
        if verbose:
            print("="*70)
            print("DOCUMENT VERIFICATION SYSTEM")
            print("="*70)
            print(f"\nUser Name: {user_name}")
            print(f"Documents to process: {list(document_paths.keys())}\n")
        
        extracted_names = {}
        
        # Process each document
        for doc_type, file_path in document_paths.items():
            if verbose:
                print(f"\n{'='*70}")
                print(f"Processing {doc_type.upper()} document: {file_path}")
                print('='*70)
            
            try:
                # Step 1: Extract text from first page
                if verbose:
                    print("Step 1: Extracting text from first page...")
                text = self.text_extractor.extract_text(file_path)
                if verbose:
                    print(f"✓ Text extracted ({len(text)} characters)")
                
                # Step 2: Classify document
                if verbose:
                    print("\nStep 2: Classifying document type...")
                detected_type = self.classifier.classify(text)
                if verbose:
                    print(f"✓ Detected type: {detected_type}")
                
                if detected_type != doc_type:
                    if verbose:
                        print(f"⚠ Warning: Expected {doc_type}, but detected {detected_type}")
                    if detected_type is None:
                        if verbose:
                            print(f"✗ Unable to classify document")
                        # Track classification failure
                        extracted_names[doc_type] = {
                            "classification_failed": True,
                            "name": None
                        }
                        continue
                
                # Step 3: Extract name
                if verbose:
                    print("\nStep 3: Extracting business name...")
                
                if doc_type == 'cheque':
                    # Use Vision API for cheque
                    if verbose:
                        print("  Using Vision API (image input)...")
                    result = self.name_extractor.extract_name_from_image(file_path, doc_type)
                else:
                    # Use text-based extraction for others
                    if verbose:
                        print("  Using Text API (text input)...")
                    result = self.name_extractor.extract_name_from_text(text, doc_type)
                
                # Dynamic key based on doc_type
                name_key = f"{doc_type}_name"
                
                if 'error' in result:
                    if verbose:
                        print(f"✗ Error: {result['error']}")
                    extracted_names[doc_type] = None
                elif name_key in result and result[name_key] and result[name_key] != "0":
                    extracted_names[doc_type] = result[name_key]
                    if verbose:
                        print(f"✓ Extracted name: {result[name_key]}")
                else:
                    if verbose:
                        print(f"✗ Name not found in document")
                    extracted_names[doc_type] = None
            
            except Exception as e:
                if verbose:
                    print(f"✗ Error processing document: {e}")
                    import traceback
                    traceback.print_exc()
                extracted_names[doc_type] = None
        
        # Step 4: Perform fuzzy matching
        if verbose:
            print("\n" + "="*70)
            print("PERFORMING FUZZY MATCHING")
            print("="*70)
        
        results = self.matcher.match_name(user_name, extracted_names)
        
        return results
    
    def print_results(self, results: Dict, verbose: bool = True):
        """
        Pretty print verification results
        
        Args:
            results: Verification results dictionary
            verbose: If True, print detailed logs. If False, only print JSON
        """
        if not verbose:
            # Only print JSON output
            json_results = self.matcher.get_json_results(results)
            print(json.dumps(json_results, indent=2))
            return
        
        # Detailed console output
        print("\n" + "="*70)
        print("VERIFICATION RESULTS")
        print("="*70)
        print(f"\nUser Name: {results['user_name']}")
        print(f"Threshold: {results['threshold']}%")
        print("\n" + "-"*70)
        
        for doc_type, match in results['matches'].items():
            print(f"\n{doc_type.upper()} Document:")
            if 'error' in match:
                print(f"  ✗ Error: {match['error']}")
            else:
                print(f"  Extracted Name: {match['document_name']}")
                print(f"  Match Score: {match['best_score']}%")
                print(f"  Confidence: {match['confidence']}")
                print(f"  Status: {'✓ PASS' if match['is_match'] else '✗ FAIL'}")
        
        print("\n" + "-"*70)
        print(f"\nOVERALL STATUS: {'✓ PASS' if results['overall_match'] else '✗ FAIL'}")
        if 'match_percentage' in results:
            print(f"Match Percentage: {results['match_percentage']}%")
        print("\n" + "="*70)


# Example usage
if __name__ == "__main__":
    # Initialize system with 90% threshold
    system = DocumentVerificationSystem(threshold=90)
    
    # User input name
    user_name = "Acmetech kacmetech Technologies Private Limited"
    
    # Document paths
    document_paths = {
        # 'gst': 'data/Acmetech GST Certificate.pdf',
        'pan': 'data/PAN-Business.jpg',
        'udhyam': 'data/Udyam Certificate.pdf',
        # "data/Acmetech Cancelled Cheque.jpg", 
        # "data/cheque.jpg",
        # "data/cheque_1.jpeg",
        # 'cheque': 'data/cheque.jpg',
        #"male_female_married_will": "data/Male_Female Married - Will.docx.pdf"
    }
    
    # ========================================
    # OPTION 1: Verbose mode (detailed logs)
    # ========================================
    # results = system.verify_documents(user_name, document_paths, verbose=True)
    # system.print_results(results, verbose=True)
    
    # ========================================
    # OPTION 2: JSON only (no logs)
    # ========================================
    results = system.verify_documents(user_name, document_paths, verbose=False)
    json_results = system.matcher.get_json_results(results)
    print(json.dumps(json_results, indent=2))