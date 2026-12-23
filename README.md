# Jarvis

A voice assistant for Windows. Say "Hey Jarvis", ask for something, and he does it and answers out loud. He lives by the clock, and an animated orb shows when he is listening, thinking or talking.

![The orb while listening, thinking and speaking](docs/orb.png)

Hearing and speaking run on your PC. Google Gemini does the thinking, on its free tier.

## Install

You need Windows 10 or 11 (64-bit, Intel or AMD), a microphone, about 8 GB of free disk space and a Google account. An NVIDIA graphics card with 4 GB of memory or more is recommended. Without one he uses a smaller speech model, so he is slower and mishears more.

1. Click **Code**, then **Download ZIP**, and extract it somewhere permanent, such as Documents.
2. Double-click `Jarvis.bat`. If Windows warns that it protected your PC, choose **More info**, then **Run anyway**.
3. Wait for the first-time setup. It downloads up to 5 GB.

He adds himself to the Start menu and **starts with Windows**. To turn that off, right-click his icon and untick **Start with Windows**.

## Connect Gemini

Jarvis thinks with Google Gemini, which has a free tier. The first time you start it, it asks for a key:

1. Open https://aistudio.google.com/apikey and sign in with a Google account.
2. Create an API key and copy it.
3. Paste it into the box Jarvis shows and press Enter.

The key is kept in Windows Credential Manager. To change it, run `.\Jarvis.bat --key`. Never put it in these files or in a chat.

## Start it

Double-click `Jarvis.bat`, or search for Jarvis in the Start menu. He lives by the clock (perhaps behind the ^ arrow; drag him onto the taskbar to keep him in view) and starts with Windows. An animated orb appears when he is listening, thinking or talking.

- Click the icon to talk without saying "Hey Jarvis".
- Right-click it to pause listening, change the voice, keep the orb on screen, stop him starting with Windows, or quit.
- To type instead of talk, quit him and run `.\Jarvis.bat --text`.

## What you can say

- "Open Spotify and Discord." / "Open WhatsApp Web on Brave." / "Close Chrome."
- "Play Blinding Lights on YouTube." / "Pause." / "Next song." / "Volume to thirty."
- "Set a timer for ten minutes." / "Remind me in an hour to call Mum."
- "What's the weather in London?" / "What's in the news?"
- "What does this error on my screen mean?" sends a picture of your main screen to Google.
- "Type: I'll be there at five." types where your cursor is and never presses Enter.
- "Open my maths homework." / "Open my downloads." / "Take a note: ..." / "Take a screenshot."
- "New tab." / "Show the desktop." / "Dim the screen to forty percent." / "Lock the PC."
- "Remember that I live in Leeds." / "Forget what I said about Leeds."
- "Think hard about this: ..." makes him take longer over it.

Simple ones are done on this PC without asking Google, so they are quicker and don't use up requests.

## Keywords

Short names work for apps and websites: "open Roblox", "open studio", "open GTA", "open YT", "open insta", "open email". To add your own, say "when I say homework, open Google Classroom", or right-click the icon and choose **My keywords**. Yours win over the built-in ones, which are in `jarvis/names.py`.

Say "Hey Jarvis" to interrupt. If Jarvis asks you something, you have a few seconds to answer without the wake word. Otherwise start with "Hey Jarvis" again, so it doesn't react to people talking nearby. `FOLLOW_UP` in the settings changes this.

## Tuning

Everything is in `jarvis/config.py`: microphone, how easily he wakes, and how long he waits for you to finish. If he keeps getting a name wrong, add it to `EXTRA_WORDS`. Restart him after a change. New abilities go in `jarvis/tools.py`.

## Good to know

- What you say after "Hey Jarvis" is sent to Google as text. Audio stays on this PC. On the free tier, Google can use that text to improve its products.
- The free tier has request limits, shown at https://aistudio.google.com/rate-limit. When the main model is slow or runs out, a backup model takes over.
- Weather comes from Open-Meteo, news from Google News and facts from Wikipedia. Full web search needs Google's paid tier.
- `.jarvis\jarvis.log` in your user profile shows what he heard and did since he last started. It stays on this PC.
- Timers are lost if you close Jarvis.
- Python, libraries and models are in the `.jarvis` folder in your user profile (about 7 GB).

## Uninstall

Untick **Start with Windows**, quit him, then delete this folder, the `.jarvis` folder in your user profile and Jarvis in the Start menu. The Gemini key is under "Jarvis" in Windows Credential Manager.

## Tests

With `%USERPROFILE%\.jarvis\venv\Scripts\python.exe`: `tests/test_parts.py` checks the tools, `tests/test_loop.py` holds a simulated conversation against a stand-in for Gemini, and `tests/bench_speech.py` measures speed.

## Credits

Speech recognition: [Whisper](https://github.com/openai/whisper) through [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Voice: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx). Wake word: [openWakeWord](https://github.com/dscripka/openWakeWord), whose ready-made models are for non-commercial use only. These are downloaded during setup and have their own licences.

This is a fan project. It is not connected to Marvel, Disney or Google.

## Licence

The code in this repository is under the [MIT licence](LICENSE). The speech models and libraries it downloads keep their own licences.
