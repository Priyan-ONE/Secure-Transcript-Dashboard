import os
from dotenv import load_dotenv
from google import genai

load_dotenv()
api_key = os.environ.get("GEMINI_API_KEY")

if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
    print("Please set your GEMINI_API_KEY in the .env file first!")
else:
    client = genai.Client(api_key=api_key)
    print("Connecting to Google Gemini to list models...")
    try:
        models = client.models.list()
        print("\nAvailable Gemini Models:")
        for model in models:
             print(f" - {model.name}")
    except Exception as e:
        print(f"Error fetching models: {e}")
