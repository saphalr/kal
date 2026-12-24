"""Call each Sarvam API for real, print latency and save the responses as fixtures."""
import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["KAL_FIXTURES"] = "record"
from app import sarvam, store  # noqa: E402

NOTE = "मेरा AC तीन हफ़्ते से ठंडा नहीं कर रहा, बजट 800 रुपये, कल सुबह किसी को बुला दो।"
VOICES = ["aditya_hi_conversational", "advait_hi_character", "mani_hi_conversational",
          "tarun_hi_conversational", "aparna_hi_customer"]


async def timed(name, call):
    start = time.perf_counter()
    try:
        result = await call
        print(f"OK    {name:34} {time.perf_counter() - start:5.2f}s  "
              f"{f'{len(result)} bytes' if isinstance(result, bytes) else result}")
        return result
    except sarvam.SarvamError as e:
        print(f"FAIL  {name:34} {e}")


async def main():
    audio = await timed("tts " + VOICES[0], sarvam.speak(NOTE, VOICES[0]))
    for voice in VOICES[1:]:
        await timed("tts " + voice, sarvam.speak("हाँ जी, बोलिए।", voice))
    if audio:
        for mode in ("codemix", "transcribe"):
            await timed("stt " + mode, sarvam.transcribe(audio, "note.mp3", "audio/mpeg", mode))
    await timed("chat", sarvam.chat("Reply in Hindi.", "नमस्ते", {
        "type": "object", "properties": {"reply": {"type": "string"}},
        "required": ["reply"], "additionalProperties": False}))
    await timed("prism", sarvam.prism({"shop": "जी पक्का, 650 रुपये, कल सुबह 11 बजे।"}, {
        "confirmed": {"type": "noul", "instructions": "Did the shopkeeper clearly confirm price and time?",
                      "criteria": {"true": "Clearly confirmed both", "false": "Vague, refused or changed them"}}}))
    print("estimated spend so far: ₹%.2f" % store.spent(), store.spend_by_api())


asyncio.run(main())
