from fastapi import FastAPI, Depends, HTTPException, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware 
from routers import gst_api, udyam_api, incorporation_api, pan_api, cheque_api
import os
from dotenv import load_dotenv

load_dotenv()

# TOKEN CONFIGURATION
VALID_TOKEN = os.getenv("API_TOKEN")

if not VALID_TOKEN:
    raise ValueError("API_TOKEN environment variable is not set")

# Security scheme for Swagger UI
security = HTTPBearer()

def verify_token(credentials: HTTPAuthorizationCredentials = Security(security)):
    """
    Verify the Bearer token
    This function will be called before every API request
    """
    token = credentials.credentials
    
    if token != VALID_TOKEN:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing authentication token"
        )
    
    return token

# FASTAPI APP
app = FastAPI(
    title="Document Processing API",
    description="API for processing GST, PAN, Cheque, Udyam, and Incorporation documents",
    version="1.0.0",
    dependencies=[Depends(verify_token)]  # Apply token check to ALL routes
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(gst_api.router)
app.include_router(udyam_api.router)
app.include_router(incorporation_api.router)
app.include_router(pan_api.router)
app.include_router(cheque_api.router)

# uvicorn main:app --reload  
# http://127.0.0.1:8000/docs