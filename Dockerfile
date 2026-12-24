# Use Python 3.11 slim image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies required for Tesseract, Poppler, EasyOCR, and image processing
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-eng \
    poppler-utils \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Set the timezone environment variable to IST                   
ENV TZ=Asia/Kolkata

# Copy requirements file
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# PRE-DOWNLOAD EASYOCR MODELS DURING BUILD (not at runtime)
RUN python -c "import easyocr; easyocr.Reader(['en'], gpu=False)" \
    || python -c "import easyocr; easyocr.Reader(['en'], gpu=False)"

# Copy application code
COPY . .

# Expose port
EXPOSE 8000

# Run the application
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]