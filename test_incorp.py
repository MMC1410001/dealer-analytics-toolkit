# Paste your prod extracted text here to test regex locally
from routers.incorporation_api import RegexExtractor

# PASTE PROD TEXT HERE - exactly as extracted
test_text = """
[Pursuant to sub-section (2) of section 7 of the Companies Act, 2013 (18 of 2013) and rule 18 of the Companies
(Incorporation) Rules, 2014]
I hereby certify that ACMETECH TECHNOLOGIES PRIVATE LIMITED is incorporated on this Ninth day of October
Two thousand seventeen under the Companies Act, 2013 (18 of 2013) and that the company is limited by shares.
The Corporate Identity Number of the company is U72900MH2017PTC 300567.
The Permanent A ccount Number (PAN) of the company is ABCDE1234F *
Given under my hand at Manesar this Ninth day of October Two thousand seventeen .
"""

extractor = RegexExtractor()
result = extractor.extract_incorporation_data(test_text)
print("Result:", result)