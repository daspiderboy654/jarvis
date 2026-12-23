"""Finds the Gemini key. It is kept in Windows Credential Manager, not in these files."""
import os
from getpass import getpass

import keyring

PLACE = ("Jarvis", "gemini-api-key")

HELP = """Jarvis needs a free Gemini key from Google:
  1. Open https://aistudio.google.com/apikey and sign in with a Google account.
  2. Create an API key and copy it.
  3. Paste it here and press Enter. The key stays hidden as you paste it."""


def load() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or keyring.get_password(*PLACE)


def ask(message: str) -> str:
    print(message)
    return getpass("Gemini key: ").strip()


def save(key: str):
    keyring.set_password(*PLACE, key)
