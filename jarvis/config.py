"""Settings. Change these to tune Jarvis."""
from pathlib import Path

HOME = Path.home() / ".jarvis"
MODELS = HOME / "models"

# Brain. These Gemini models have a free tier, each with its own request limit. When measured, Flash-Lite answered in
# about 2 seconds; Helium took 2 to 7 and allows only 5 free requests a minute, so it is kept for backup and hard questions.
FAST_MODEL = "gemini-3.5-flash-lite"
FAST_THINKING = "minimal"          # minimal is quickest; low, medium and high are smarter but slower
BACKUP_MODEL = "gemini-helium"     # takes over when the first is slow or out of requests
DEEP_MODEL = "gemini-helium"
DEEP_THINKING = "high"
ASK_BACKUP_AFTER = 4.0             # seconds without an answer before the backup model is asked as well
GIVE_UP_AFTER = 20.0               # seconds of silence from Gemini before he says it is too slow
GOOGLE_SEARCH = False              # True adds full web search, but only works on Google's paid tier
NEW_CONVERSATION_AFTER = 15 * 60   # seconds of silence before the conversation starts afresh

# Voice: pick one by right-clicking his icon, or add your own mix.
# Each is a blend of voices with their shares, a speed, and whether to add the "AI in the room" sound.
VOICES = {
    "Butler": ({"bm_george": 0.6, "bm_lewis": 0.4}, 1.05, True),
    "Butler, plain": ({"bm_george": 0.6, "bm_lewis": 0.4}, 1.05, False),
    "Smooth": ({"bm_george": 0.5, "bm_daniel": 0.5}, 1.08, True),
    "Deep": ({"bm_lewis": 0.75, "bm_george": 0.25}, 1.05, True),
    "Crisp": ({"bm_fable": 0.4, "bm_george": 0.6}, 1.08, True),
    "Original": ({"bm_george": 1.0}, 1.1, False),
}
DEFAULT_VOICE = "Butler"

# Listening. None = Windows default device, or part of a device name, e.g. "USB PnP".
MIC = None
SPEAKER = None
WAKE_THRESHOLD = 0.5        # lower = easier to wake, more false alarms
SPEECH_THRESHOLD = 0.5      # how sure it must be that a sound is speech
END_SILENCE = 0.65          # seconds of quiet that mean you finished; raise it if you get cut off
IGNORE_QUIETER_BY = 9       # ignore voices this many decibels quieter than your "Hey Jarvis"
LONGEST_REQUEST = 20        # seconds
LANGUAGE = "en"
EXTRA_WORDS = []            # names he keeps getting wrong, e.g. ["Ahmed", "Birmingham"]
FOLLOW_UP = "questions"     # when you can reply without "Hey Jarvis": "questions" (he asked you one), "always" or "never"
INSTANT_COMMANDS = True     # do simple things like "open Spotify" on the PC, without asking Gemini
FOLLOW_UP_WINDOW = 6.0      # how many seconds you get to do that
