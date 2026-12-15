import os
from openai import OpenAI
from yamper import config

client = OpenAI(
    api_key=config.GOOGLE_API_KEY,
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
)

print("Testing Gemini via OpenAI SDK...")
try:
    response = client.chat.completions.create(
        model="gemini-1.5-flash",
        messages=[{"role": "user", "content": "say hello"}]
    )
    print("Response:", response.choices[0].message.content)
except Exception as e:
    print("Error:", e)
