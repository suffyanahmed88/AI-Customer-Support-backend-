# test_simple.py
import requests

NGROK_URL = "https://78f6c30adf2b.ngrok-free.app"

print("=" * 60)
print("SIMPLE CALL TEST")
print("=" * 60)

response = requests.post(
    f"{NGROK_URL}/simple-test-call",
    json={
        "to_number": "+923129046168",
        "base_url": NGROK_URL
    }
)

if response.status_code == 200:
    result = response.json()
    print(f"\n Call initiated!")
    print(f"Call SID: {result.get('call_sid')}")
    print(f"\n Answer phone and speak!")
    print("   1. AI: 'What type of glass needs repair?'")
    print("   2. You: 'Windshield'")
    print("   3. AI: 'Can you tell me your name?'")
    print("   4. You: 'John Smith'")
    print("   5. AI: 'Thank you!'")
else:
    print(f" Error: {response.text}")

print("=" * 60)