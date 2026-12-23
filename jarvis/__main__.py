"""Start Jarvis: python -m jarvis  (--text to type instead of talk, --key to change the Gemini key)"""
import argparse
import ctypes
import sys
import threading


def connect(announce, ask_key, new_key=False):
    """ask_key(message) gets a key from the user, or None if they give up."""
    from . import key
    from .brain import Brain, bad_key, offline
    api_key, message = None if new_key else key.load(), key.HELP
    asked = False
    while True:
        if not api_key:
            api_key, asked = ask_key(message), True
            if not api_key:
                sys.exit("No Gemini key was entered.")
        brain = Brain(announce, api_key)
        try:
            brain.check()
        except Exception as e:
            if bad_key(e):
                message = "Google didn't accept that key. A brand new key can take a minute to start working.\n" + key.HELP
                api_key = None
                continue
            if not offline(e):
                raise
            print("Can't reach Google right now. Jarvis can't answer until the internet is back.")
        else:
            if asked:
                key.save(api_key)
        return brain


def only_one():
    """Two copies would both hear and answer you."""
    only_one.handle = ctypes.WinDLL("kernel32", use_last_error=True).CreateMutexW(None, False, "Local\\JarvisVoiceAssistant")
    if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
        ctypes.windll.user32.MessageBoxW(None, 'Jarvis is already running. Say "Hey Jarvis", or look for his icon by the '
                                         "clock (it may be behind the ^ arrow).", "Jarvis", 0x40040)
        sys.exit()


def text_mode(new_key):
    from . import key
    from .brain import explain
    brain = connect(lambda text: print(f"\nJarvis: {text}"), key.ask, new_key)
    print("Type to Jarvis. Ctrl+C to quit.")
    while True:
        text = input("\nYou: ").strip()
        if not text:
            continue
        try:
            brain.reply(text, lambda t: print(t, end="", flush=True), threading.Event())
        except Exception as e:
            print(f"{explain(e)}\n   [problem: {type(e).__name__}: {e}]")


def main():
    parser = argparse.ArgumentParser(prog="jarvis")
    parser.add_argument("--text", action="store_true", help="type instead of talking; replies are printed")
    parser.add_argument("--key", action="store_true", help="enter a different Gemini key, then type to test it")
    args = parser.parse_args()
    if args.text or args.key:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        try:
            return text_mode(args.key)
        except (KeyboardInterrupt, EOFError):
            return print("\nGoodbye, sir.")

    only_one()
    from .window import LOG, run
    sys.stdout = sys.stderr = open(LOG, "w", encoding="utf-8", buffering=1)     # there is no window to print to
    run()


if __name__ == "__main__":
    main()
