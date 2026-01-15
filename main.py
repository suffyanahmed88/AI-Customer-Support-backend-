import os
import json
from datetime import datetime
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, JSONResponse
from dotenv import load_dotenv
from twilio.twiml.voice_response import VoiceResponse, Connect, Say, Gather
from twilio.rest import Client
import uvicorn
from fastapi.middleware.cors import CORSMiddleware
from conversation import ConversationState
from service import classify_intent, answer_faq, extract_single_field

load_dotenv()

app = FastAPI()

# Store active call sessions
CALL_SESSIONS = {}
# ✅ NEW: Store base URLs for each call
CALL_BASE_URLS = {}
INCOMING_CALLS = {}

# Twilio configuration
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_API_KEY_SID = os.getenv("TWILIO_API_KEY_SID")
TWILIO_API_SECRET = os.getenv("TWILIO_API_SECRET")
TWILIO_NUMBER = os.getenv("TWILIO_NUMBER")

# Initialize Twilio client
twilio_client = Client(TWILIO_API_KEY_SID, TWILIO_API_SECRET, TWILIO_ACCOUNT_SID)

# LiveKit configuration
LIVEKIT_URL = os.getenv("LIVEKIT_URL")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET")


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def health_check():
    return {"status": "WindshieldHUB Agent is running"}

# ✅ FIXED: Simple Test Call with base_url storage
@app.post("/simple-test-call")
async def simple_test_call(request: Request):
    """Simple outbound call - FIXED VERSION"""
    data = await request.json()
    to_number = data.get("to_number")
    base_url = data.get("base_url")
    
    if not to_number:
        return JSONResponse(status_code=400, content={"error": "to_number required"})
    
    if not base_url:
        return JSONResponse(status_code=400, content={"error": "base_url required"})
    
    # ✅ Clean up base_url (remove trailing slash)
    base_url = base_url.rstrip('/')
    
    try:
        print(f"\n{'='*60}")
        print(f"📞 Making call to: {to_number}")
        print(f"🌐 Base URL: {base_url}")
        print(f"📡 TwiML URL will be: {base_url}/simple-twiml")
        print(f"{'='*60}\n")
        
        # Make call with base_url as query parameter
        call = twilio_client.calls.create(
            to=to_number,
            from_=TWILIO_NUMBER,
            url=f"{base_url}/simple-twiml?base_url={base_url}",  # ✅ Pass base_url
            method="POST",
            status_callback=f"{base_url}/call-status",
            status_callback_event=['initiated', 'ringing', 'answered', 'completed']
        )
        
        # ✅ Store base_url for this call
        CALL_BASE_URLS[call.sid] = base_url
        
        print(f"✅ Call initiated: {call.sid}")
        print(f"✅ Stored base_url for call: {base_url}")
        
        return {
            "success": True,
            "call_sid": call.sid,
            "status": call.status,
            "to": to_number,
            "from": TWILIO_NUMBER,
            "twiml_url": f"{base_url}/simple-twiml"
        }
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(status_code=500, content={"error": str(e)})

# ✅ Get all incoming calls for frontend
@app.get("/get-incoming-calls")
async def get_incoming_calls():
    """Get all incoming calls for frontend display"""
    return {
        "success": True,
        "calls": list(INCOMING_CALLS.values())
    }

# ✅ Incoming call handler - stores call and waits for agent action
@app.api_route("/incoming-call", methods=["GET", "POST"])
async def incoming_call(request: Request):
    """Handle incoming Twilio call - store it and wait for agent"""
    
    if request.method == "POST":
        form_data = await request.form()
        call_sid = form_data.get("CallSid")
        from_number = form_data.get("From")
        to_number = form_data.get("To")
    else:
        call_sid = request.query_params.get("CallSid")
        from_number = request.query_params.get("From")
        to_number = request.query_params.get("To")
    
    print(f"\n{'='*60}")
    print(f"📞 INCOMING CALL!")
    print(f"   From: {from_number}")
    print(f"   To: {to_number}")
    print(f"   Call SID: {call_sid}")
    print(f"{'='*60}\n")
    
    if not call_sid:
        response = VoiceResponse()
        response.say("Error processing call. Please try again.", voice="Polly.Joanna")
        return Response(content=str(response), media_type="application/xml")
    
    base_url = get_base_url(request, call_sid)
    
    # Store incoming call for frontend
    INCOMING_CALLS[call_sid] = {
        "call_sid": call_sid,
        "phone": from_number,
        "to_number": to_number,
        "status": "ringing",
        "duration": 0,
        "timestamp": datetime.now().isoformat(),
        "action": "pending"  # pending, accepted, declined
    }
    
    # Store base URL for this call
    CALL_BASE_URLS[call_sid] = base_url
    
    # Create conversation state
    if call_sid not in CALL_SESSIONS:
        CALL_SESSIONS[call_sid] = ConversationState(call_sid)
    
    # Return TwiML that plays ringing sound and waits
    # The call will be connected when agent accepts via /accept-call endpoint
    response = VoiceResponse()
    
    # Play ringing/hold music while waiting for agent
    response.say(
        "Please hold while we connect you to an agent.",
        voice="Polly.Joanna"
    )
    
    # Redirect to check-call-status endpoint every 5 seconds
    # This keeps the call alive while waiting for agent action
    response.redirect(f"{base_url}/check-call-status?call_sid={call_sid}", method="GET")
    
    print(f"✅ Stored incoming call: {call_sid}")
    print(f"⏳ Waiting for agent to accept/decline...")
    
    return Response(content=str(response), media_type="application/xml")

# ✅ Check call status - keeps call alive while waiting for agent
@app.api_route("/check-call-status", methods=["GET", "POST"])
async def check_call_status(request: Request):
    """Check if call has been accepted/declined by agent"""
    
    call_sid = request.query_params.get("call_sid") or (await request.form()).get("CallSid")
    
    if not call_sid or call_sid not in INCOMING_CALLS:
        response = VoiceResponse()
        response.say("Call not found. Goodbye.", voice="Polly.Joanna")
        response.hangup()
        return Response(content=str(response), media_type="application/xml")
    
    call_info = INCOMING_CALLS[call_sid]
    action = call_info.get("action", "pending")
    
    response = VoiceResponse()
    
    if action == "accepted":
        # Agent accepted - connect the call
        base_url = CALL_BASE_URLS.get(call_sid)
        response.redirect(f"{base_url}/simple-twiml?call_sid={call_sid}", method="GET")
    elif action == "declined":
        # Agent declined - reject call
        response.say("Sorry, we are unable to take your call at this time. Please try again later.", voice="Polly.Joanna")
        response.hangup()
    else:
        # Still waiting - play hold music and check again
        response.pause(length=3)
        base_url = CALL_BASE_URLS.get(call_sid)
        response.redirect(f"{base_url}/check-call-status?call_sid={call_sid}", method="GET")
    
    return Response(content=str(response), media_type="application/xml")

# ✅ Agent accepts call
@app.post("/accept-call")
async def accept_call(request: Request):
    """Agent accepts incoming call"""
    data = await request.json()
    call_sid = data.get("call_sid")
    
    if not call_sid:
        return JSONResponse(status_code=400, content={"error": "call_sid required"})
    
    if call_sid not in INCOMING_CALLS:
        return JSONResponse(status_code=404, content={"error": "Call not found"})
    
    # Update call status
    INCOMING_CALLS[call_sid]["action"] = "accepted"
    INCOMING_CALLS[call_sid]["status"] = "in-progress"
    INCOMING_CALLS[call_sid]["accepted_at"] = datetime.now().isoformat()
    
    print(f"\n{'='*60}")
    print(f"✅ AGENT ACCEPTED CALL")
    print(f"   Call SID: {call_sid}")
    print(f"{'='*60}\n")
    
    # Update call via Twilio API to redirect to conversation flow
    try:
        base_url = CALL_BASE_URLS.get(call_sid)
        if base_url:
            # Update the call to redirect to conversation
            call = twilio_client.calls(call_sid).update(
                url=f"{base_url}/simple-twiml?call_sid={call_sid}",
                method="POST"
            )
            print(f"✅ Updated Twilio call to connect")
    except Exception as e:
        print(f"⚠️ Could not update call via API: {e}")
        # Call will be redirected on next check-call-status
    
    return JSONResponse(content={
        "success": True,
        "message": "Call accepted",
        "call_sid": call_sid
    })

# ✅ Agent declines call
@app.post("/decline-call")
async def decline_call(request: Request):
    """Agent declines incoming call"""
    data = await request.json()
    call_sid = data.get("call_sid")
    
    if not call_sid:
        return JSONResponse(status_code=400, content={"error": "call_sid required"})
    
    if call_sid not in INCOMING_CALLS:
        return JSONResponse(status_code=404, content={"error": "Call not found"})
    
    # Update call status
    INCOMING_CALLS[call_sid]["action"] = "declined"
    INCOMING_CALLS[call_sid]["status"] = "declined"
    
    print(f"\n{'='*60}")
    print(f"❌ AGENT DECLINED CALL")
    print(f"   Call SID: {call_sid}")
    print(f"{'='*60}\n")
    
    # Hang up the call via Twilio API
    try:
        call = twilio_client.calls(call_sid).update(status="completed")
        print(f"✅ Ended Twilio call")
    except Exception as e:
        print(f"⚠️ Could not end call via API: {e}")
    
    return JSONResponse(content={
        "success": True,
        "message": "Call declined",
        "call_sid": call_sid
    })

def get_base_url(request: Request, call_sid: str = None) -> str:
    """Get base URL from stored call data or query params"""
    
    # 1. Try to get from call storage
    if call_sid and call_sid in CALL_BASE_URLS:
        base_url = CALL_BASE_URLS[call_sid]
        print(f"📦 Retrieved stored base_url: {base_url}")
        return base_url
    
    # 2. Try to get from query params
    base_url = request.query_params.get("base_url")
    if base_url:
        base_url = base_url.rstrip('/')
        print(f"🔗 Got base_url from query: {base_url}")
        return base_url
    
    # 3. Try to detect from headers (fallback)
    host = request.headers.get('host')
    x_forwarded_proto = request.headers.get('x-forwarded-proto', 'https')
    
    # Check if it's ngrok
    if 'ngrok' in host or '.app' in host:
        base_url = f"https://{host}"
    else:
        base_url = f"{x_forwarded_proto}://{host}"
    
    print(f"🔍 Detected base_url from headers: {base_url}")
    return base_url.rstrip('/')

# ✅ FIXED: Simple TwiML endpoint
@app.api_route("/simple-twiml", methods=["GET", "POST"])
async def simple_twiml(request: Request):
    """TwiML response - FIXED with proper URL handling"""
    
    # Get CallSid from form data
    if request.method == "POST":
        form_data = await request.form()
        call_sid = form_data.get("CallSid")
    else:
        call_sid = request.query_params.get("CallSid")
    
    print(f"\n{'='*60}")
    print(f"🎙️ TwiML endpoint hit!")
    print(f"📞 Call SID: {call_sid}")
    print(f"{'='*60}\n")
    
    # ✅ Get base URL using helper function
    base_url = get_base_url(request, call_sid)
    
    # ✅ Store base_url for this call if we have call_sid
    if call_sid and call_sid not in CALL_BASE_URLS:
        CALL_BASE_URLS[call_sid] = base_url
        print(f"📦 Stored base_url for call {call_sid}: {base_url}")
    
    print(f"📡 Using base URL: {base_url}")
    print(f"🔗 Next action will be: {base_url}/handle-speech")
    
    response = VoiceResponse()
    
    # Initial greeting
    response.say(
        "Hello! This is Windshield Hub . What type of glass needs repair?",
        voice="Polly.Joanna-Neural"
    )
    
    # Gather speech with proper URL
    gather = Gather(
        input='speech',
        action=f'{base_url}/handle-speech',
        method='POST',
        timeout=60,
        speech_timeout='auto'
    )
    gather.say("Please tell me now.", voice="Polly.Joanna")
    response.append(gather)
    
    # Fallback
    response.say("I didn't hear anything. Goodbye.", voice="Polly.Joanna")
    
    xml_content = str(response)
    print(f"📤 Sending TwiML:\n{xml_content}\n")
    
    return Response(content=xml_content, media_type="application/xml")

# ✅ FIXED: Handle speech with proper error handling
@app.post("/handle-speech")
async def handle_speech(request: Request):
    """Handle first speech input - FIXED with better error handling"""
    try:
        form_data = await request.form()
        speech_result = form_data.get("SpeechResult", "")
        call_sid = form_data.get("CallSid")
        
        print(f"\n{'='*60}")
        print(f"🎤 User said: {speech_result}")
        print(f"📞 Call SID: {call_sid}")
        print(f"{'='*60}\n")
        
        # ✅ Get base URL
        base_url = get_base_url(request, call_sid)
        
        response = VoiceResponse()
        
        if speech_result and len(speech_result.strip()) > 0:
            print(f"✅ Valid speech detected: {speech_result}")
            
            response.say(
                f"You said: {speech_result}. Let me help you with that.",
                voice="Polly.Joanna"
            )
            
            # Ask for name
            gather = Gather(
                input='speech',
                action=f'{base_url}/handle-name',
                method='POST',
                timeout=60,
                speech_timeout='auto'
            )
            gather.say("Can you tell me your full name?", voice="Polly.Joanna")
            response.append(gather)
            
            # Fallback if no response
            response.say("I didn't hear your name. Let me try again.", voice="Polly.Joanna")
            response.redirect(f'{base_url}/handle-name')
            
        else:
            print("⚠️ No speech detected or empty response")
            response.say("I didn't catch that. Let me try again.", voice="Polly.Joanna")
            response.redirect(f'{base_url}/simple-twiml')
        
        xml_content = str(response)
        print(f"\n📤 Sending TwiML from handle-speech:")
        print(f"{xml_content}\n")
        
        return Response(content=xml_content, media_type="application/xml")
        
    except Exception as e:
        print(f"\n❌ ERROR in handle-speech: {e}")
        import traceback
        traceback.print_exc()
        
        # Return error TwiML
        response = VoiceResponse()
        response.say("Sorry, there was an error. Please try again later.", voice="Polly.Joanna")
        return Response(content=str(response), media_type="application/xml")

# ✅ FIXED: Handle name with better error handling
@app.post("/handle-name")
async def handle_name(request: Request):
    """Handle name input - FIXED"""
    try:
        form_data = await request.form()
        speech_result = form_data.get("SpeechResult", "")
        call_sid = form_data.get("CallSid")
        
        print(f"\n{'='*60}")
        print(f"👤 Name received: {speech_result}")
        print(f"📞 Call SID: {call_sid}")
        print(f"{'='*60}\n")
        
        # ✅ Get base URL
        base_url = get_base_url(request, call_sid)
        
        # Create conversation state if not exists
        if call_sid not in CALL_SESSIONS:
            CALL_SESSIONS[call_sid] = ConversationState(call_sid)
        
        state = CALL_SESSIONS[call_sid]
        
        # Save name
        if speech_result and len(speech_result.strip()) > 0:
            state.data["customer_name"] = speech_result
            print(f"✅ Saved name: {speech_result}")
        else:
            print("⚠️ Empty name received")
        
        response = VoiceResponse()
        
        # Get next field to collect
        next_field = state.next_missing_field()
        
        if next_field:
            question = state.get_next_question()
            print(f"❓ Next question: {question}")
            
            gather = Gather(
                input='speech',
                action=f'{base_url}/collect-all-fields',
                method='POST',
                timeout=60,
                speech_timeout='auto'
            )
            gather.say(question, voice="Polly.Joanna")
            response.append(gather)
            
            # Fallback
            response.say("I didn't hear that. Let me continue.", voice="Polly.Joanna")
            response.redirect(f'{base_url}/collect-all-fields')
        else:
            response.say("Thank you! We have all information.", voice="Polly.Joanna")
        
        xml_content = str(response)
        print(f"\n📤 Sending TwiML from handle-name:")
        print(f"{xml_content}\n")
        
        return Response(content=xml_content, media_type="application/xml")
        
    except Exception as e:
        print(f"\n❌ ERROR in handle-name: {e}")
        import traceback
        traceback.print_exc()
        
        response = VoiceResponse()
        response.say("Sorry, there was an error. Goodbye.", voice="Polly.Joanna")
        return Response(content=str(response), media_type="application/xml")

# ✅ FIXED: Collect all fields
@app.post("/collect-all-fields")
async def collect_all_fields(request: Request):
    """Collect remaining fields - FIXED"""
    try:
        form_data = await request.form()
        speech_result = form_data.get("SpeechResult", "")
        call_sid = form_data.get("CallSid")
        
        print(f"\n{'='*60}")
        print(f"🎤 User response: {speech_result}")
        print(f"📞 Call SID: {call_sid}")
        print(f"{'='*60}\n")
        
        # ✅ Get base URL
        base_url = get_base_url(request, call_sid)
        
        state = CALL_SESSIONS.get(call_sid)
        if not state:
            print("⚠️ No session found, creating new one")
            state = ConversationState(call_sid)
            CALL_SESSIONS[call_sid] = state
        
        # Save current field response
        if speech_result and len(speech_result.strip()) > 0 and state.current_field:
            result = extract_single_field(speech_result, state.current_field)
            value = result.get(state.current_field)
            
            if value:
                print(f"✅ Saved {state.current_field}: {value}")
                state.save_value(value)
            else:
                print(f"⚠️ Saving raw: {state.current_field} = {speech_result}")
                state.data[state.current_field] = speech_result
                state.current_field = None
        
        response = VoiceResponse()
        
        # Check for next field
        next_field = state.next_missing_field()
        
        if next_field:
            question = state.get_next_question()
            print(f"❓ Next field: {next_field}")
            print(f"❓ Question: {question}")
            
            gather = Gather(
                input='speech',
                action=f'{base_url}/collect-all-fields',
                method='POST',
                timeout=60,
                speech_timeout='auto'
            )
            gather.say(question, voice="Polly.Salli")
            response.append(gather)
            
            # Fallback
            response.say("I didn't hear that. Let me continue.", voice="Polly.Joanna")
            response.redirect(f'{base_url}/collect-all-fields')
        else:
            # All done!
            print(f"\n{'='*60}")
            print("✅ ALL FIELDS COLLECTED!")
            print(f"{'='*60}")
            print(json.dumps(state.data, indent=2))
            print(f"{'='*60}\n")
            
            response.say(
                "Perfect! I have all your details. Our team will contact you shortly. Thank you!",
                voice="Polly.Joanna"
            )
            
            # Cleanup
            if call_sid in CALL_SESSIONS:
                del CALL_SESSIONS[call_sid]
            if call_sid in CALL_BASE_URLS:
                del CALL_BASE_URLS[call_sid]
        
        xml_content = str(response)
        print(f"\n📤 Sending TwiML from collect-all-fields:")
        print(f"{xml_content}\n")
        
        return Response(content=xml_content, media_type="application/xml")
        
    except Exception as e:
        print(f"\n❌ ERROR in collect-all-fields: {e}")
        import traceback
        traceback.print_exc()
        
        response = VoiceResponse()
        response.say("Sorry, there was an error. Goodbye.", voice="Polly.Joanna")
        return Response(content=str(response), media_type="application/xml")

# ✅ Call status tracking
@app.post("/call-status")
async def call_status(request: Request):
    """Track call status"""
    form_data = await request.form()
    call_sid = form_data.get("CallSid")
    call_status = form_data.get("CallStatus")
    
    print(f"\n📊 Call Status Update:")
    print(f"   SID: {call_sid}")
    print(f"   Status: {call_status}\n")

    # Update frontend-visible call state
    if call_sid in INCOMING_CALLS:
        INCOMING_CALLS[call_sid]["status"] = call_status
        
        # Update duration if call is in progress
        if call_status == "in-progress":
            # You can calculate duration here if needed
            pass
        
    # Cleanup on call completion
    if call_status in ['completed', 'failed', 'busy', 'no-answer', 'declined']:
        if call_sid in CALL_SESSIONS:
            del CALL_SESSIONS[call_sid]
        if call_sid in CALL_BASE_URLS:
            del CALL_BASE_URLS[call_sid]
        # Keep INCOMING_CALLS for frontend history (optional - remove if you want)
        # if call_sid in INCOMING_CALLS:
        #     del INCOMING_CALLS[call_sid]
        print(f"🧹 Cleaned up session for call: {call_sid}")
    
    return Response(status_code=200)

if __name__ == "__main__":
    print(f"\n{'='*60}")
    print("🚀 WindshieldHUB Voice Agent Starting...")
    print(f"   📡 Make sure your ngrok URL is set correctly!")
    print(f"   🔗 Example: https://xxxx.ngrok-free.app")
    print(f"{'='*60}\n")
    uvicorn.run(app, host="0.0.0.0", port=8000)