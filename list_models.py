import os
from dotenv import load_dotenv
from zhipuai import ZhipuAI

load_dotenv()
client = ZhipuAI(api_key=os.environ.get("GLM_API_KEY"))

print("Connecting to ZhipuAI API to list models...")
try:
    # Attempting to fetch models
    # Some older or specific versions of the SDK might not directly support .models in the same way as OpenAI,
    # but we will try the standard approach.
    models_response = client.models.list()
    for model in models_response.data:
         print(f"Model ID: {model.id}")
except Exception as e:
    print(f"Error fetching models via client.models.list(): {e}")
    
    # Fallback to direct HTTP request if the SDK method doesn't work
    print("\nAttempting direct HTTP request to bigmodel API...")
    import requests
    api_key = os.environ.get("GLM_API_KEY")
    # Zhipu API key is usually id.secret
    headers = {
        "Authorization": f"Bearer {api_key}"
    }
    try:
        # standard openai compatible endpoint
        res = requests.get("https://open.bigmodel.cn/api/paas/v4/models", headers=headers)
        if res.status_code == 200:
            data = res.json()
            if "data" in data:
                 print("\nAvailable Models:")
                 for m in data["data"]:
                      print(f" - {m.get('id')}")
            else:
                 print("Response JSON:", data)
        else:
            print(f"HTTP Error {res.status_code}: {res.text}")
    except Exception as http_e:
         print(f"HTTP request failed: {http_e}")
