"""What the tools, the voice loop and the windows share. No other part of Jarvis is imported here."""
show_dashboard = None       # set by the window: show_dashboard(True or False)
timers = None               # the running Timers
planner = None              # the calendar and lists
phone = None                # the link to the user's phone, once Jarvis is running
asked = 0                   # requests since he started
