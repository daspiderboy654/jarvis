"""What the tools, the voice loop and the windows share. No other part of Jarvis is imported here."""
show_dashboard = None       # set by the window: show_dashboard(True or False)
timers = None               # the running Timers
planner = None              # the calendar and lists
phone = None                # the link to the user's phone, once Jarvis is running
asked = 0                   # requests since he started
said, said_at = "", 0.0     # the user's latest words, and when
question = ""               # what has to be asked before going on, if a tool said "not done yet"
recent = []                 # their last few requests, as (when, words)
hands_free = False          # in a conversation that needs no "Hey Jarvis"
