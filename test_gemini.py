import os
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv(override=True)
api_key = os.getenv("GEMINI_API_KEY", "").strip()

http_kwargs = {"timeout": 30000}  # 30 seconds in milliseconds
if hasattr(types, "HttpRetryOptions"):
    http_kwargs["retry_options"] = types.HttpRetryOptions(attempts=1)

client = genai.Client(
    api_key=api_key,
    http_options=types.HttpOptions(**http_kwargs),
)

models_to_test = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-helium",
]

for model_name in models_to_test:
    print(f"\nTesting: {model_name} ...")
    start = time.time()
    try:
        response = client.models.generate_content(
            model=model_name,
            contents="Reply with only: OK",
        )
        elapsed = time.time() - start
        print(f"  SUCCESS in {elapsed:.2f}s -> Reply: {response.text!r}")
    except Exception as e:
        elapsed = time.time() - start
        print(f"  FAILED in {elapsed:.2f}s -> {type(e).__name__}: {e}")
