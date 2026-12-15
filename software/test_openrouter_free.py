import os
from openai import OpenAI
from yamper import config

client = OpenAI(
    api_key=config.OPENROUTER_API_KEY,
    base_url="https://openrouter.ai/api/v1"
)

print("Testing OpenRouter free model...")
try:
    response = client.chat.completions.create(
        model="google/gemini-2.0-flash-exp:free",
        messages=[{"role": "user", "content": "say hello"}]
    )
    print("Response:", response.choices[0].message.content)
except Exception as e:
    print("Error:", e)
