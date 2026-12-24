import os
import base64
from PIL import Image
from io import BytesIO
import google.generativeai as genai
from dotenv import load_dotenv

# Load environment variables
load_dotenv()
os.getenv("GOOGLE_API_KEY")

# Set up the model configuration for text generation
generation_config = {
    "temperature": 0,
    "max_output_tokens": 2000,
}

genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))
model = genai.GenerativeModel(model_name = 'gemini-2.5-flash',generation_config=generation_config)

# Function to decode Base64 image and process it
def verify_image(img_base64):
    # Decode base64 image
    img_data = base64.b64decode(img_base64)
    img = Image.open(BytesIO(img_data))

    # Define the query
    query = """
    Analyze the uploaded image of the cheque and provide the following details strictly based on the predefined categories below. Ensure that the output adheres only to the categories listed and does not introduce any new or unrelated information.
    pay_name: In the cheque who is the pay. 
    Important: Do not generate or infer any other details or categories beyond those explicitly listed.
    I want the answer in JSON format as:
    {{"pay_name":""}} 
    """
    #{{"Color":"", "Occasion":"", "Prints&Patterns":"", "BagType":""}} 

    # Send the query and the image to the model
    response = model.generate_content([query, img], stream=True)
    result = response.resolve()
    return response.text


# Example usage
def main():
    # Read the image file and convert it to Base64
    image_path = r"data/cheque.jpg" # Provide your image path
    with open(image_path, "rb") as img_file:
        img_content = img_file.read()
        img_base64 = base64.b64encode(img_content).decode('utf-8')

    # Call the verify_image function to process the image
    verification_result = verify_image(img_base64)
    print(verification_result)

if __name__ == "__main__":
    main()