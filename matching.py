from rapidfuzz import fuzz
import re
from typing import Dict, List, Optional
import json
from pathlib import Path

# For PDF and Image processing
try:
    import PyPDF2
    import pytesseract
    from PIL import Image
    import pdf2image
    
    # Configure Tesseract path
    pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
except ImportError:
    print("Installing required packages...")
    print("Run: pip install PyPDF2 pytesseract Pillow pdf2image rapidfuzz")


class ImprovedDocumentNameExtractor:
    """Enhanced extractor with better patterns for GST and Udhyam documents"""
    
    def __init__(self):
        # Improved pattern definitions
        self.patterns = {
            'GST': [
                #r'Legal\s+Name\s+([A-Z][A-Z\s&.,\-()]+(?:PRIVATE\s+LIMITED|LIMITED|LTD|LLP|PVT\s+LTD)?)', **
                r'Legal\s+Name\s+([A-Z][A-Z\s&.,\-()])',

            ],
            'PAN': [
                r'Name\s*[:\-]?\s*([A-Z][A-Z\s&.,\-()])',
                #r'Name\s*[:\-]?\s*([A-Z][A-Z\s&.,\-()]+?(?:PRIVATE\s+LIMITED|LIMITED|LTD|LLP|PVT\s+LTD|FOUNDATION|TRUST))', **
                # r'[A-Z]{5}\d{4}[A-Z]\s+([A-Z][A-Z\s&.,\-()]+?)\s+(?:\d{2}/\d{2}/\d{4}|Date|Male|Female)',
                # r'\b([A-Z][A-Z\s&]+(?:PRIVATE\s+LIMITED|LIMITED|LTD|LLP|PVT\s+LTD|FOUNDATION|TRUST))\b',
            ],
            'Udhyam': [
                r'NAME\s+OF\s+ENTERPRISE\s+([A-Z][A-Z/\s&.,\-()]+?)(?=\s+(?:TYPE|MAJOR|FLAT|UDYAM|ADDRESS|SOCIAL))',
                # r'NAME\s+OF\s+ENTERPRISE\s+([A-Z][A-Z/\s&.,\-()]+?(?:PRIVATE\s+LIMITED|LTD|LLP|PVT\s+LTD|LIMITED))(?=\s+(?:TYPE|MAJOR|FLAT|UDYAM|ADDRESS|SOCIAL))',   **
                # r'NAME\s+OF\s+ENTERPRISE\s+(?:M/S\s+)?([A-Z][A-Z\s&.,\-()]+?)\s+(?:PRIV\s*ATE\s+LIMITED|PVT\s+LTD|LIMITED|LTD|LLP)',
                # r'NAME\s+OF\s+ENTERPRISE[:\s]+(?:M/S\s+)?([A-Z][A-Z\s]+)\s+(?:PRIVATE\s+LIMITED|PVT\s+LTD)',
            ],
            # 'Incorporation': [
            #     r'certify\s+that\s+([A-Z][A-Za-z0-9\s&.,\-()]+?)\s+is\s+incorporated',
            #     r'certify\s+that\s+([A-Z][A-Z\s]+(?:PRIVATE\s+LIMITED|PVT\s+LTD|LIMITED|LTD))',
            #     r'Company\s+Name\s*[:\-]?\s*([A-Z][A-Za-z0-9\s&.,\-()]+)',
            # ],
            'Cheque': [
                r'(?:Pay|PAY)\s+([A-Z][A-Z\s&.,\-()]+?)(?=\s+(?:OR\s+BEARER|or\s+bearer|OR\s+ORDER|RUPEES|Rs\.|DATE|ACCOUNT))',
                r'(?:Pay|PAY)[:\s]+([A-Z][A-Z\s]+?)(?=\s+RUPEES|\s+Rs\.)',
                r'(?:Pay|PAY)\s+([A-Z][A-Z\s]{5,40}?)\s+(?:OR|RUPEES|Rs)',
            ],
        }
    
    def extract_text_from_pdf(self, pdf_path: str, max_pages: int = 2) -> str:
        """Extract text from PDF file with enhanced OCR (first 2 pages only)"""
        try:
            text = ""
            with open(pdf_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                total_pages = len(pdf_reader.pages)
                pages_to_process = min(max_pages, total_pages)
                
                print(f"  PDF has {total_pages} pages, processing first {pages_to_process} page(s)")
                
                for i in range(pages_to_process):
                    page_text = pdf_reader.pages[i].extract_text()
                    if page_text:
                        text += page_text + "\n"
            
            # If PDF is scanned/image-based or has minimal text, use OCR
            if len(text.strip()) < 100:
                print("  Using OCR for scanned PDF...")
                images = pdf2image.convert_from_path(pdf_path)
                text = ""
                pages_to_process = min(max_pages, len(images))
                
                for i in range(pages_to_process):
                    print(f"  Processing page {i+1}...")
                    ocr_text = pytesseract.image_to_string(images[i], lang='eng')
                    text += ocr_text + "\n"
            
            return text
        except Exception as e:
            print(f"Error extracting PDF text: {e}")
            return ""
    
    def extract_text_from_image(self, image_path: str) -> str:
        """Extract text from image using OCR with better configuration"""
        try:
            image = Image.open(image_path)
            custom_config = r'--oem 3 --psm 6'
            text = pytesseract.image_to_string(image, lang='eng', config=custom_config)
            return text
        except Exception as e:
            print(f"Error extracting image text: {e}")
            return ""
    
    def extract_text(self, file_path: str) -> str:
        """Extract text from document based on file type"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            return self.extract_text_from_pdf(file_path)
        elif file_ext in ['.jpg', '.jpeg', '.png', '.tiff', '.bmp']:
            return self.extract_text_from_image(file_path)
        elif file_ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        else:
            raise ValueError(f"Unsupported file format: {file_ext}")
    
    def clean_extracted_name(self, name: str) -> str:
        """Clean up extracted name with special handling for OCR errors"""
        if not name:
            return ""
        
        # Remove M/S or M/s prefix at the beginning
        name = re.sub(r'^M/S\.?\s*', '', name, flags=re.IGNORECASE)
        name = re.sub(r'^M/s\.?\s*', '', name)

        # Fix common OCR spacing errors
        name = re.sub(r'PRIV\s+ATE', 'PRIVATE', name)
        name = re.sub(r'LIM\s+ITED', 'LIMITED', name)
        name = re.sub(r'TECHN\s+OLOGIES', 'TECHNOLOGIES', name)
        name = re.sub(r'FOUND\s+ATION', 'FOUNDATION', name)
        
        # Remove extra whitespace
        name = ' '.join(name.split())
        
        # Remove common document field keywords
        unwanted_keywords = [
            'TYPE OF ENTERPRISE', 'TYPE', 'MAJOR ACTIVITY', 
            'FLAT', 'ADDRESS', 'UDYAM', 'SOCIAL CATEGORY',
            'DATE OF', 'REGISTRATION'
        ]
        for keyword in unwanted_keywords:
            if keyword in name.upper():
                idx = name.upper().index(keyword)
                name = name[:idx].strip()
        
        # Remove trailing punctuation
        name = name.rstrip('.,;:-')
        
        # Remove number prefixes
        name = re.sub(r'^\d+\.\s*', '', name)
        
        # Ensure proper spacing around common words
        name = re.sub(r'(\w)(PRIVATE|LIMITED|LTD|LLP|FOUNDATION)', r'\1 \2', name)
        
        return name.strip()
    
    def extract_name(self, text: str, doc_type: str) -> Optional[str]:
        """Extract business name from text based on document type"""
        if doc_type not in self.patterns:
            return None
        
        print(f"\n  --- Attempting name extraction for {doc_type} ---")
        print(f"  Text length: {len(text)} characters")
        print(f"  First 500 chars of text:\n  {text[:500]}")
        
        # Try each pattern for the document type
        for i, pattern in enumerate(self.patterns[doc_type]):
            print(f"  Trying pattern {i+1}: {pattern[:80]}...")
            
            matches = re.findall(pattern, text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
            if matches:
                print(f"  Found {len(matches)} matches with pattern {i+1}")
                
                for match in matches:
                    cleaned = self.clean_extracted_name(match)
                    print(f"  Cleaned match: '{cleaned}'")
                    
                    if len(cleaned) > 3 and not cleaned.isdigit():
                        if not any(keyword in cleaned.upper() for keyword in ['TYPE OF', 'MAJOR', 'FLAT', 'ADDRESS']):
                            print(f"  ✓ Valid name found: {cleaned}")
                            return cleaned
                        else:
                            print(f"  ✗ Match contains unwanted keywords, skipping")
        
        print("  ✗ No matches found with predefined patterns")
        
        # Fallback pattern
        fallback_pattern = r'\b([A-Z][A-Z\s]+(?:PRIVATE\s+LIMITED|PVT\.?\s+LTD\.?|LIMITED|LTD\.?|LLP|OPC|FOUNDATION|TRUST))\b'
        matches = re.findall(fallback_pattern, text)
        if matches:
            cleaned = self.clean_extracted_name(max(matches, key=len))
            print(f"  Found with fallback pattern: {cleaned}")
            return cleaned
        
        print("  ✗ No name found with fallback pattern either")
        return None


class SimplifiedDocumentNameMatcher:
    """Simplified fuzzy matching without suffix validation"""
    
    def __init__(self, threshold: int = 90):
        """
        Initialize matcher with threshold
        
        Args:
            threshold: Minimum score for a match (default 90)
        """
        self.threshold = threshold
    
    def normalize_name(self, name: str) -> str:
        """
        Normalize name for comparison - simple and clean
        """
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
        
        print(f"\n  Comparing:")
        print(f"    User Input: '{name1}'")
        print(f"    Document: '{name2}'")
        print(f"    Normalized: '{norm1}' vs '{norm2}'")
        
        #Calculate fuzzy scores
        scores = {
            'simple_ratio': fuzz.ratio(norm1, norm2),
            'partial_ratio': fuzz.partial_ratio(norm1, norm2),
            'token_sort_ratio': fuzz.token_sort_ratio(norm1, norm2),
            'token_set_ratio': fuzz.token_set_ratio(norm1, norm2),
        }
        
        # Weighted average - balanced approach
        scores['weighted_average'] = (
            scores['simple_ratio'] * 0.30 +      # Exact match with order
            scores['token_sort_ratio'] * 0.40 +  # Order-independent
            scores['token_set_ratio'] * 0.30     # Subset matching
            #scores['simple_ratio'] 
        )
        
        print(f"  Scores:")
        for score_name, score_val in scores.items():
            print(f"    - {score_name}: {score_val:.2f}%")
        
        return scores
            
    def match_name(self, user_name: str, document_names: Dict[str, str]) -> Dict:
        """Match user-entered name against all document names"""
        results = {
            'user_name': user_name,
            'matches': {},
            'overall_match': False,
            'recommendations': [],
            'threshold': self.threshold
        }
        
        for doc_type, doc_name in document_names.items():
            if not doc_name:
                results['matches'][doc_type] = {
                    'document_name': None,
                    'error': 'Name not extracted',
                    'is_match': False
                }
                continue
                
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
        
        # Overall assessment - requires ALL documents to match
        valid_matches = [m for m in results['matches'].values() if 'error' not in m]
        if valid_matches:
            match_count = sum(1 for m in valid_matches if m['is_match'])
            total_docs = len(valid_matches)
            
            results['overall_match'] = match_count == total_docs
            results['match_percentage'] = round((match_count / total_docs) * 100, 2)
            results['recommendations'] = self._generate_recommendations(results['matches'])
        
        return results

    def get_json_results(self, results: Dict) -> Dict:
        """
        Generate clean JSON output with status for each document
        """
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
                    'score': match['best_score']
                }
            
            # Add reason for failure if applicable
                if not match['is_match']:
                    reasons = []
                    if match['best_score'] < self.threshold:
                        reasons.append(f"Score {match['best_score']}% below threshold {self.threshold}%")
                    if 'token_validation' in match and not match['token_validation']['is_valid']:
                        reasons.append(match['token_validation']['reason'])
                    doc_info['reason'] = '; '.join(reasons)
            
                json_output['documents'][doc_type] = doc_info
    
        return json_output
    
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
    
    def _generate_recommendations(self, matches: Dict) -> List[str]:
        recommendations = []
        failed_matches = []
        
        for doc, result in matches.items():
            if 'error' in result:
                recommendations.append(f"⚠ {doc}: {result['error']}")
            elif not result['is_match']:
                failed_matches.append(doc)
        
        if not failed_matches:
            recommendations.append("✓ All documents match perfectly with the entered name.")
        else:
            recommendations.append(
                f"✗ VERIFICATION FAILED for: {', '.join(failed_matches)}"
            )
            recommendations.append(
                "  Please verify that the business name is entered correctly."
            )
            recommendations.append(
                "  Note: Minor spelling differences will cause match failure."
            )
        
        return recommendations
    
    def print_results(self, results: Dict):
        """Pretty print the matching results"""
        print("\n" + "="*70)
        print("DOCUMENT NAME VERIFICATION RESULTS")
        print("="*70)
        print(f"\nUser Entered Name: {results['user_name']}")
        print(f"Matching Threshold: {results['threshold']}%")
        print("\n" + "-"*70)
        
        for doc_type, match in results['matches'].items():
            print(f"\n{doc_type} Document:")
            if 'error' in match:
                print(f"  ✗ Error: {match['error']}")
            else:
                print(f"  Extracted Name: {match['document_name']}")
                print(f"  Best Score: {match['best_score']}%")
                print(f"  Confidence: {match['confidence']}")
                print(f"  Match Status: {'✓ MATCHED' if match['is_match'] else '✗ NOT MATCHED'}")
                
                if 'scores' in match:
                    print(f"  Detailed Scores:")
                    for score_name, score_val in match['scores'].items():
                        if score_name != 'weighted_average':
                            print(f"    - {score_name}: {score_val:.2f}%")
        
        print("\n" + "-"*70)
        print(f"\nOVERALL ASSESSMENT:")
        print(f"  Match Status: {'✓ PASSED' if results['overall_match'] else '✗ FAILED'}")
        if 'match_percentage' in results:
            print(f"  Match Percentage: {results['match_percentage']}%")
        
        print(f"\nRECOMMENDATIONS:")
        for rec in results['recommendations']:
            print(f"  {rec}")
        print("\n" + "="*70 + "\n")


class SimplifiedDocumentVerificationSystem:
    """Simplified document verification system"""
    
    def __init__(self, threshold: int = 90):
        """
        Initialize verification system
        
        Args:
            threshold: Minimum matching score (default 90)
        """
        self.extractor = ImprovedDocumentNameExtractor()
        self.matcher = SimplifiedDocumentNameMatcher(threshold=threshold)
    
    def process_documents(self, user_name: str, document_paths: Dict[str, str]) -> Dict:
        """Process uploaded documents and match against user name"""
        print("="*70)
        print("STARTING DOCUMENT VERIFICATION (FUZZY MATCHING ONLY)")
        print("="*70)
        print(f"\nUser Name: {user_name}")
        print(f"Documents to process: {list(document_paths.keys())}")
        print()
        
        # Extract names from all documents
        document_names = {}
        
        for doc_type, file_path in document_paths.items():
            print(f"\n{'='*70}")
            print(f"Processing {doc_type} document: {file_path}")
            print('='*70)
            
            try:
                # Extract text
                text = self.extractor.extract_text(file_path)
                print(f"✓ Text extracted ({len(text)} characters)")
                
                # Extract name
                name = self.extractor.extract_name(text, doc_type)
                if name:
                    print(f"✓ Name found: {name}")
                    document_names[doc_type] = name
                else:
                    print(f"✗ Name not found")
                    document_names[doc_type] = None
            
            except Exception as e:
                print(f"✗ Error: {e}")
                import traceback
                traceback.print_exc()
                document_names[doc_type] = None
        
        print("\n" + "="*70)
        print("PERFORMING FUZZY MATCHING")
        print("="*70)
        
        # Perform fuzzy matching
        results = self.matcher.match_name(user_name, document_names)
        
        return results


if __name__ == "__main__":
    # Initialize the system
    system = SimplifiedDocumentVerificationSystem(threshold=90)
    
    # Test cases
    user_name = "acmetech technologies private ltd"
    
    # Paths to uploaded documents
    document_paths = {
        #'GST': 'data/Acmetech GST Certificate.pdf',
        #'PAN': 'data/PAN-Business.jpg',
        #'Udhyam': 'data/Udyam Certificate.pdf',
        #'Cheque': 'data/cheque_1.jpeg',
    }
 
    # Process and verify
    results = system.process_documents(user_name, document_paths)
    
    # Display results (console output)
    system.matcher.print_results(results)

    # Generate and save JSON output
    json_results = system.matcher.get_json_results(results)

    # with open('verification_results.json', 'w') as f:
    #     json.dump(json_results, f, indent=2)

    print("\n" + "="*70)
    print("JSON OUTPUT:")
    print("="*70)
    print(json.dumps(json_results, indent=2))
    # print("\nResults saved to verification_results.json")

