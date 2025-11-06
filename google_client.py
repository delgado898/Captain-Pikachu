import gspread
from google.oauth2.service_account import Credentials
import json
from config import GOOGLE_CREDENTIALS_JSON, SHEET_NAME

def get_google_client():
    """Initialize and return Google Sheets client"""
    if not GOOGLE_CREDENTIALS_JSON:
        raise ValueError("GOOGLE_CREDENTIALS_JSON environment variable is not set")
    
    creds_dict = json.loads(GOOGLE_CREDENTIALS_JSON)
    creds = Credentials.from_service_account_info(
        creds_dict,
        scopes=[
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive"
        ]
    )
    return gspread.authorize(creds)

def get_sheet(tab_name):
    """Get a specific worksheet from the Google Sheet"""
    client = get_google_client()
    return client.open(SHEET_NAME).worksheet(tab_name)
