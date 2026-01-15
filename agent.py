import logging
import os
import json
import httpx
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import JobContext, WorkerOptions, cli, AgentSession
from livekit.plugins import elevenlabs, openai, silero

load_dotenv()

logger = logging.getLogger("windshield-agent")
logger.setLevel(logging.INFO)

# FastAPI server URL
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")


async def entrypoint(ctx: JobContext):
    """LiveKit agent entrypoint"""
    
    logger.info(f"🎯 Agent connecting to room: {ctx.room.name}")
    await ctx.connect()

    # Get participant
    participant = await ctx.wait_for_participant()
    call_sid = participant.identity  # Use participant identity as call_sid
    
    logger.info(f"👤 Participant: {call_sid}")

    # Setup TTS with ElevenLabs
    eleven_key = os.getenv("ELEVEN_API_KEY") or os.getenv("ELEVENLABS_API_KEY")
    tts = elevenlabs.TTS(
        api_key=eleven_key,
        model="eleven_flash_v2_5",
        voice_id="EXAVITQu4vr4xnSDxMaL"
    )

    # Create agent session
    session = AgentSession(
        vad=silero.VAD.load(),
        stt=openai.STT(model="whisper-1"),
        llm=openai.LLM(model="gpt-4o-mini", temperature=0.7),
        tts=tts,
        preemptive_generation=False,
    )

    await session.start(room=ctx.room)

    # Initial greeting
    await session.say(
        "Thank you for calling Windshield HUB. Tell me what happened.",
        allow_interruptions=True
    )

    # Listen for user speech
    @session.on("user_speech_committed")
    async def on_user_speech(msg):
        transcript = msg.content
        
        # Send transcript to FastAPI for processing
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    f"{API_BASE_URL}/process-transcript",
                    json={"call_sid": call_sid, "transcript": transcript}
                )
                result = response.json()
                
                if result.get("response"):
                    await session.say(result["response"], allow_interruptions=True)
                    
            except Exception as e:
                logger.error(f"Error processing transcript: {e}")

    logger.info("✅ Agent is now active")


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))