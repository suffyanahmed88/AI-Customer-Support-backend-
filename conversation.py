import random

REQUIRED_FIELDS = [
    "customer_name",
    "vehicle_year",
    "vehicle_make",
    "vehicle_model",
    "damaged_glass",
    "service_zip_code",
    "has_camera_sensors",
    "customer_email",
    "service_location",
    "payment_method",
    "appointment_date",
    "appointment_time",
]

QUESTION_VARIANTS = {
    "customer_name": [
        "Can I get your full name, please?",
        "May I have your name?",
        "Could you tell me your full name?"
    ],
    "vehicle_year": [
        "What year is your vehicle?",
        "Could you tell me the vehicle's year?",
        "What year was your car made?"
    ],
    "vehicle_make": [
        "And what make is it?",
        "Which brand is your vehicle?",
        "What's the make of your vehicle?"
    ],
    "vehicle_model": [
        "Which model do you have?",
        "What's the model of your car?",
        "Can you tell me the vehicle model?"
    ],
    "damaged_glass": [
        "Which piece of glass is damaged?",
        "Which glass needs service?",
        "Can you tell me which part is broken?"
    ],
    "service_zip_code": [
        "What's the ZIP code where the vehicle is located?",
        "Can you share the ZIP code for service?",
        "What ZIP code should we use?"
    ],
    "has_camera_sensors": [
        "Does it have any cameras or sensors near the mirror?",
        "Are there sensors or cameras around the windshield?",
        "Does your vehicle have camera sensors?"
    ],
    "customer_email": [
        "What's a good email for confirmations?",
        "Can you give me your email address?",
        "Which email should we use to reach you?"
    ],
    "service_location": [
        "Where will the service take place?",
        "What's the service location?",
        "Where should we come to fix it?"
    ],
    "payment_method": [
        "How would you like to handle payment?",
        "What's your preferred payment method?",
        "How will you be paying?"
    ],
    "appointment_date": [
        "Which day works best for you?",
        "When would you like to schedule?",
        "What date works for the service?"
    ],
    "appointment_time": [
        "What time of day works best?",
        "At what time should we arrive?",
        "When would you like us to come?"
    ]
}


class ConversationState:
    def __init__(self, call_sid: str):
        self.call_sid = call_sid
        self.data = {}
        self.current_field = None
        self.mode = "router"  # router, faq, quote
        self.last_transcript = ""

    def next_missing_field(self):
        """Get next field that needs to be collected"""
        for field in REQUIRED_FIELDS:
            if not self.data.get(field):
                return field
        return None

    def get_next_question(self):
        """Get random variant of next question"""
        self.current_field = self.next_missing_field()
        if not self.current_field:
            return None
        return random.choice(QUESTION_VARIANTS[self.current_field])

    def save_value(self, value):
        """Save extracted value for current field"""
        if value and self.current_field:
            self.data[self.current_field] = value
            self.current_field = None

    def is_complete(self):
        """Check if all fields are collected"""
        return self.next_missing_field() is None