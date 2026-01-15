import json
import logging
import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

logger = logging.getLogger("windshield-service")
logger.setLevel(logging.INFO)

# ✅ Initialize OpenAI client
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

FAQ_DATA = {
    "services": (
        "WindshieldHUB offers windshield replacement, windshield repair, windshield installation, "
        "and replacement or repair for door glass, back glass, rear door glass, vent glass, and "
        "quarter glass. We also provide convenient mobile services at your location."
    ),
    "repair_vs_replace": (
        "Small chips or cracks smaller than a dollar bill may be repairable. "
        "If the damage is large, affects visibility, or is in the driver's line of sight, "
        "a windshield replacement is recommended."
    ),
    "schedule": (
        "You can schedule service by filling out our online quote form, calling 1-800-711-1669, "
        "or emailing quotes@windshieldhub.com. We serve customers across all states."
    ),
    "replacement_time": (
        "Most windshield replacements take between 30 minutes and 1.5 hours depending on the vehicle."
    ),
    "chip_or_crack": (
        "If your windshield is chipped or cracked, contact WindshieldHUB as soon as possible. "
        "Avoid driving with damaged glass as it can compromise your safety."
    ),
    "crack_repair": (
        "Yes, small cracks can often be repaired. Our technicians evaluate the size, location, "
        "and severity to determine if repair is safe and effective."
    ),
    "oem_vs_aftermarket": (
        "OEM glass is made by the original manufacturer of your vehicle's glass. "
        "Aftermarket glass is made by third-party companies. Both meet safety standards; "
        "the main difference is the branding logo."
    ),
    "mobile_service": (
        "Yes, WindshieldHUB offers mobile windshield replacement services at your home, workplace, "
        "or preferred location."
    ),
    "crack_causes": (
        "Cracks and chips are caused by flying debris, rocks, temperature changes, road hazards, "
        "and structural stress on the glass."
    ),
    "driving_with_crack": (
        "Driving with a cracked windshield is unsafe. Cracks can spread and impair visibility, "
        "so repairs should be handled promptly."
    ),
    "chip_repair_time": (
        "Windshield chip repairs usually take 30 to 60 minutes."
    ),
    "all_vehicles": (
        "We service all makes and models of vehicles, including cars, SUVs, and commercial trucks."
    ),
    "extreme_weather": (
        "Yes, we can repair windshield damage in extreme heat, cold, rain, or snow."
    )
}


def classify_intent(user_text: str) -> str:
    """Classify user intent: faq, quote, or unknown"""
    prompt = f"""
You are a call intake router for an auto glass company.

Classify the user's intent into exactly one category:

- faq      (asking general question, prices, insurance, warranty, hours, etc)
- quote    (wants to place order, fix windshield, schedule service)
- unknown

IMPORTANT: 
- If the user says "code", "quack", or "goat", they likely mean "QUOTE".
- If they want to "start", "schedule", or "replace", classify as 'quote'.

Return ONLY JSON:
{{ "intent": "faq|quote|unknown" }}

User said: "{user_text}"
"""

    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "system", "content": prompt}],
            temperature=0
        )
        result = json.loads(response.choices[0].message.content)
        return result.get("intent", "unknown")
    except Exception as e:
        logger.error(f"Intent classification error: {e}")
        return "unknown"


def answer_faq(question: str) -> str:
    """Answer FAQ using knowledge base"""
    prompt = f"""
Answer the customer's question using ONLY this knowledge base:

{json.dumps(FAQ_DATA, indent=2)}

If answer is not found, say: "I can help you with a quote for replacement."

User: "{question}"
"""

    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "system", "content": prompt}],
            temperature=0.3
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        logger.error(f"FAQ answering error: {e}")
        return "I can help you with a quote for replacement."


def extract_single_field(speech: str, field: str) -> dict:
    """Extract single field value from user speech"""
    system_prompt = f"""
You are a strict JSON extraction engine.

Extract only this field: {field}

Rules:
- Return ONLY valid JSON: {{ "{field}": value or null }}
- Normalize email formats.
- Convert yes/no to true/false when field is has_camera_sensors.
- Extract year as 4-digit number.
- For damaged_glass, use one of: windshield, rear window, side window, other
"""

    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": speech}
            ],
            temperature=0
        )
        content = response.choices[0].message.content.strip()
        return json.loads(content)
    except Exception as e:
        logger.error(f"Field extraction error: {e}")
        return {field: None}