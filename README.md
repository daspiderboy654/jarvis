# Jarvis

A voice assistant for Windows. Say "Hey Jarvis", ask for something, and he does it and answers out loud. He lives by the clock, and an animated orb shows when he is listening, thinking or talking.

![The orb while listening, thinking and speaking](docs/orb.png)

Hearing and speaking run on your PC. The thinking is done by Google Gemini on its free tier, or by [another AI you choose](#choose-the-ai-model), including one running on your own PC.

**[Download the latest version](https://github.com/daspiderboy654/jarvis/releases/latest)**

## Install

You need Windows 10 or 11 (64-bit, Intel or AMD), a microphone, about 8 GB of free disk space and a Google account. An NVIDIA graphics card with 4 GB of memory or more is recommended. Without one he uses a smaller speech model, so he is slower and mishears more.

1. Open the [latest release](https://github.com/daspiderboy654/jarvis/releases/latest), download **Source code (zip)** and extract it somewhere permanent, such as Documents.
2. Double-click `Jarvis.bat`. If Windows warns that it protected your PC, choose **More info**, then **Run anyway**.
3. Wait for the first-time setup. It downloads up to 5 GB.

He adds himself to the Start menu and **starts with Windows**. To turn that off, right-click his icon and untick **Start with Windows**.

### Update from an older version

He tells you when a new version is out. Quit him from his icon, download the new zip, extract it over the old folder and double-click `Jarvis.bat`. Your keys, keywords, calendar, lists and voice are kept, because they live in the `.jarvis` folder in your user profile. Only changes you made to `jarvis/config.py` need making again.

## Connect Gemini

Jarvis thinks with Google Gemini, which has a free tier. The first time you start it, it asks for a key:

1. Open https://aistudio.google.com/apikey and sign in with a Google account.
2. Create an API key and copy it.
3. Paste it into the window Jarvis shows and click **Use this**.

The key is kept in Windows Credential Manager. To change it, right-click his icon and choose **AI model**. Never put it in these files or in a chat.

## Choose the AI model

Right-click his icon and choose **AI model**. Pick a service, paste its key if it needs one, and choose a model. He tries it out before switching, and tells you if it can't work.

| Service | Cost | Notes |
|---|---|---|
| Google Gemini | Free tier | The default. **Automatic** uses the fastest model and has two in reserve, or pick any Gemini model |
| Groq | Free tier | Very fast, but its free limits can be too small for him |
| OpenRouter | Mostly paid | One key for hundreds of models, including Claude, GPT and Llama |
| OpenAI | Paid | GPT models |
| Ollama, LM Studio | Free | Runs on your PC, so what you say never leaves it. Needs a strong graphics card and a model that supports tools |

Only the service you pick is used. Paid services charge your own account. Small models make more mistakes with his tools.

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
- "Type: I'll be there at five." types where your cursor is. Add "and send it" and he presses Enter too.
- "Who won the last Formula One race?" / "How much is a PS5 Pro?" searches the web.
- "Tell me when my download finishes."
- "Open my maths homework." / "Open my downloads." / "Take a note: ..." / "Take a screenshot."
- "New tab." / "Show the desktop." / "Dim the screen to forty percent." / "Lock the PC."
- "Switch to Discord." / "Summarise what I copied."
- "Remember that I live in Leeds." / "Forget what I said about Leeds."
- "Think hard about this: ..." makes him take longer over it.

Simple ones are done on this PC without asking Google, so they are quicker and don't use up requests.

## Working on your screen

He can use the window in front of you: "click subscribe", "click the first video", "click the gear icon", "scroll down", "summarise this page". Documents too: "summarise my history essay" reads Word, PowerPoint and text files without opening them.

Before he sends, posts, deletes or agrees to something, he asks, unless you said exactly that, such as "click send". Before anything that looks like spending money, he always asks. He goes by the words on the button, so keep an eye on him on pages that matter.

## Messaging people

"Send the link for my owl tracker on GitHub to Sam on Discord." He finds the link, opens Discord, finds Sam and sends it, then takes you back to what you were doing. "Tell mum I'm running late on WhatsApp" and "open my chat with Sam" work too. It uses Discord, WhatsApp, Telegram, Instagram, Messenger, Slack, Teams or Snapchat, in the app or in your browser, wherever you are already signed in.

- The first time he messages somebody, he reads out whose chat he found and what he would send, and waits for your yes. After that, asking is enough, for one message each time.
- He learns the names of people you message, and how they get misheard. Names stay in `contacts.json` in `%USERPROFILE%\.jarvis`, and go to the AI with your requests so that it can recognise them.
- He checks that the right chat is open before he types and again before he sends. If two people fit, he asks which one. If you had something half typed there, he leaves it alone.
- He writes what you say with proper spelling, capital letters and punctuation.
- He types as you would, so the chat comes to the front for a few seconds. Don't type during that time, and the PC can't be locked.
- "Write an email to my teacher about the trip" fills in an email in Gmail for you to check. He doesn't send it.

It has sent messages on the real Discord. The other apps have only been tested against stand-ins, so check the first few messages there, and please open an issue if one gives you trouble.

## Finding links

In the middle of a conversation, say "pull up a link for that", and he works out what "that" was. He looks at your public GitHub projects and releases, pages you visited before, YouTube and the web, and checks that a page exists before he offers it. "Copy the link to this page" works as well.

To find "the page I was reading yesterday", he searches your browser history on your PC. Only the few pages that match go to the AI, and never sign-in pages, banks or addresses with a key in them. Set `FIND_IN_HISTORY = False` in `config.py` to switch this off.

## Just talking

Say "Hey Jarvis, let's talk" and you can go back and forth without "Hey Jarvis" each time. Say "that's all", or go quiet for twenty seconds, to finish.

## Command centre

Say "open the command centre", or right-click his icon and choose **Command centre**. It shows him listening and talking, the clock, live graphs of your PC, the weather, your calendar, your lists and any timers. With two screens it opens on the second one. Press Esc or say "close the command centre" to close it, and double-click it to switch between full screen and a window.

![The command centre](docs/command-centre.png)

- "I live in Leeds." sets the town for the weather.
- "Put the dentist in my calendar for Friday at three." He reminds you out loud 15 minutes before, or tells you what you missed if he was off. Plans can repeat: "remind me every weekday at eight to pack my bag."
- "What's on my calendar tomorrow?" / "Cancel the dentist."
- "Add homework to my to-do list." / "What's on my shopping list?" / "Tick off homework."
- "Good morning." or "Brief me." reads out the weather, your day and your to-do list.

The calendar is Jarvis's own, kept on this PC. It isn't linked to Google or Outlook.

## Your own phrases

Say "Wakey wakey, Jarvis" when you sit down, and he opens your apps while he wishes you good morning and has a quick chat. Any words can do this. Teach him out loud:

- "Hey Jarvis, make the words wakey wakey open the apps Discord, Spotify and Brave."
- "Hey Jarvis, when I say game time, open Steam and Discord."
- "Make the words game time also open Spotify." / "What are my phrases?" / "Forget the words game time."

Then say the words together with his name: "Game time, Jarvis." There is no need for "Hey Jarvis" first, though with very short phrases it can help.

He knows the time of day. "Make the words wakey wakey open Netflix in the evening" gives a phrase something different to do at night, and "run wakey wakey by itself every weekday at eight" starts it for you. Greetings such as "wakey wakey" or "daddy's home" come with a chat of two or three lines, and other phrases just get done. "Chat with me when I say game time" changes that.

You can also right-click his icon and choose **My phrases**.

## Routines

Say "make a routine called movie time: open Netflix, set the volume to sixty and dim the screen to thirty". After that, "Hey Jarvis, movie time" does it all. "Remove the movie time routine" deletes it.

## Without being asked

He speaks up when the laptop battery is low, the disk is nearly full or an NVIDIA graphics card is overheating. Set `ALERTS = False` in the settings to turn that off.

## On your phone

Text Jarvis, or send him voice messages, from anywhere through Telegram. Your PC has to be on, awake and online.

1. Right-click his icon and choose **Connect my phone**.
2. In Telegram, message @BotFather, send `/newbot`, follow the steps and copy the token into Jarvis's box.
3. Find your new bot in Telegram, press **Start** and send it the code Jarvis shows.

- Text him anything you would say out loud. Send a voice message and he answers in his own voice.
- Timers and calendar reminders reach your phone as voice messages, as well as being said aloud.
- "Text me the shopping list." / "Send a screenshot to my phone."
- Commands sent while the PC was off are not run later. He tells you what he missed instead.

He only answers the Telegram account that sent the code. Bots can't make phone calls, so he can't ring you. Bot chats aren't end-to-end encrypted, so Telegram could read them. If the token ever leaks, send `/revoke` to BotFather and connect again.

## Keywords

Short names work for apps and websites: "open Roblox", "open studio", "open GTA", "open YT", "open insta", "open email". To add your own, say "make homework a nickname for Google Classroom", or right-click the icon and choose **My keywords**. Yours win over the built-in ones, which are in `jarvis/names.py`.

Say "Hey Jarvis" to interrupt. If Jarvis asks you something, you have a few seconds to answer without the wake word. Otherwise start with "Hey Jarvis" again, so it doesn't react to people talking nearby. `FOLLOW_UP` in the settings changes this.

## Tuning

Everything is in `jarvis/config.py`: microphone, how easily he wakes, and how long he waits for you to finish. If he keeps getting a name wrong, add it to `EXTRA_WORDS`. Restart him after a change. New abilities go in `jarvis/tools.py`.

## Good to know

- What you say after "Hey Jarvis" is sent as text to the AI service you chose, which is Google unless you change it. Audio stays on this PC. On the free tier, Google can use that text to improve its products.
- The free tier has request limits, shown at https://aistudio.google.com/rate-limit. When a model is slow or runs out, the next one takes over.
- Once a day he asks GitHub whether there is a newer version. Nothing about you is sent, and he never installs it himself.
- Weather comes from Open-Meteo, news from Google News and facts from Wikipedia. Web search uses Google's free Gemma models, which are sometimes busy; then he makes do with news and Wikipedia. With an AI other than Gemini he always does.
- "Summarise this page" sends the text of the window in front to your AI service, and "summarise my essay" sends that document. Only when you ask.
- To catch your own phrases, he checks on this PC what was said whenever he thinks he heard his name. Nothing is sent anywhere unless it was a phrase or "Hey Jarvis".
- When you pause, he starts working out an answer before he is sure you have finished, and drops it if you carry on. That is quicker but uses a few more requests. `HEAD_START = False` turns it off.
- `.jarvis\jarvis.log` in your user profile shows what he heard and did since he last started. It stays on this PC.
- Timers are lost if you close Jarvis. The calendar and lists are kept, in `.jarvis\planner.json` in your user profile.
- When you ask about them, your calendar and lists are sent to Google like anything else you say.
- Python, libraries and models are in the `.jarvis` folder in your user profile (about 7 GB).

## Uninstall

Untick **Start with Windows**, quit him, then delete this folder, the `.jarvis` folder in your user profile and Jarvis in the Start menu. The Gemini key is under "Jarvis" in Windows Credential Manager.

## Tests

With `%USERPROFILE%\.jarvis\venv\Scripts\python.exe`: `tests/test_parts.py` checks the tools, `tests/test_models.py` checks the other AI services, routines and alerts against stand-ins, `tests/test_screen.py` checks clicking and reading in a small practice window, `tests/test_messages.py` checks finding links and messaging with practice copies of the chat apps, so nobody is messaged, `tests/test_phone.py` checks the Telegram link against a stand-in, `tests/test_phrases.py` checks your own phrases, `tests/test_phrases_aloud.py` says them out loud, `tests/test_interrupt.py` checks cutting him off, `tests/test_loop.py` holds a simulated conversation against a stand-in for Gemini, and `tests/bench_speech.py` measures speed.

## Credits

Speech recognition: [Whisper](https://github.com/openai/whisper) through [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Voice: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx). Wake word: [openWakeWord](https://github.com/dscripka/openWakeWord), whose ready-made models are for non-commercial use only. These are downloaded during setup and have their own licences.

This is a fan project. It is not connected to Marvel, Disney or Google.

## Licence

The code in this repository is under the [MIT licence](LICENSE). The speech models and libraries it downloads keep their own licences.
