"""Picks which tools go along with a request. Describing all of them every time made each answer about 0.3 seconds slower."""
import re

ALWAYS = {"open_app", "open_website", "play_on_youtube", "control_media", "set_volume", "search_web", "look_up", "get_weather",
          "look_at_screen", "read_window", "click_on", "think_hard", "remember", "more_abilities"}
# When words like these come up, those tools go along too. If a guess is wrong, the AI calls more_abilities and gets everything.
SOMETIMES = [(re.compile(words, re.I), set(tools.split())) for words, tools in [
    (r"\b(?:clos|quit|exit|switch|swap|go back|bring)|minimi|maximi", "close_app switch_to_app press_shortcut"),
    (r"\b(?:click|press|scroll|typ|writ|say|repl|answer|message|send|submit|enter|select|tab|window|page|article|screen|cop(?:y|ied)|"
     r"past|cut|undo|redo|save|find|search|log ?in|fill|button|link|box|dictat|full|snap|desktop|refresh|go to|post)",
     "scroll press_enter type_text press_shortcut read_clipboard switch_to_app"),
    (r"\b(?:send|sent|text|messag|msg|dm|tell|ask|reply|repl|respond|share|forward|ping|chat|invite|wish|let \w+ know|discord|whats ?app|telegram|insta|"
     r"messenger|slack|teams|snap|friend|e-?mail|gmail|letter|(?:say|write|give) .+ to)", "send_message open_chat write_email find_link read_window"),
    (r"\b(?:link|url|address|site|website|page|article|pull|bring up|find|show me|repo|git ?hub|video|copy|share|send|was (?:on|reading|watching|looking))",
     "find_link copy_text open_website"),
    (r"\b(?:user ?name|my git ?hub (?:is|name|account|user))\b", "set_my_github"),
    (r"\b(?:remind|calendar|schedul|appoint|meeting|plan|list|shopping|grocer|buy|to.?do|today|tomorrow|tonight|week|month|"
     r"day|morning|afternoon|evening|night|birthday|every|timer|alarm|minute|hour|second|half|clock|at \w+|busy|free|"
     r"event|cancel|remove|delete|add|put|tick|cross|done|finish|homework|exam|brief|routine|when i say|wake|don't forget|need to|have to)|"
     r"\d|(?:mon|tues|wednes|thurs|fri|satur|sun)day",
     "set_timer check_timers add_to_calendar check_calendar remove_from_calendar add_to_list read_list tick_off "
     "save_routine remove_routine daily_briefing"),
    (r"\b(?:news|headline|happening|latest|world|politic|score|won|election)", "get_news"),
    (r"\b(?:live|living|home|town|city|moved?|from|weather|rain|umbrella|cold|hot|warm|coat)", "set_home_town"),
    (r"\b(?:battery|cpu|memory|ram|disk|space|storage|slow|lag|pc|computer|laptop|lock|bright|dim|dark|screen ?shot|capture|picture)",
     "pc_status lock_pc set_brightness take_screenshot"),
    (r"\b(?:file|folder|document|homework|essay|picture|photo|video|song|pdf|word|download|note|jot|open|read|summar)",
     "open_file read_file take_note tell_me_when_download_finishes"),
    (r"\b(?:forget|remember|know about me|keyword|when i say|call it|means?|nickname|shortcut)", "forget add_keyword remove_keyword"),
    (r"\b(?:words?|phrases?|key ?words?|code ?words?|i say|say|saying|wak(?:e|ey|y)|teach|every time|any ?time)\b", "save_phrase remove_phrase"),
    (r"\b(?:phone|telegram|text me|send|message)", "message_phone send_screenshot_to_phone"),
    (r"\b(?:command|dash ?board|control room|hud|cent(?:re|er))", "command_centre"),
    (r"\b(?:talk|chat|listen|conversation|hey jarvis|stay|keep)", "conversation_mode"),
]]


# Requests that take a few steps or some working out get more thought. The rest stay quick.
BIGGER = re.compile(r"\b(?:send|share|forward|message|text|tell|reply|e-?mail|dm)\b.*\b(?:link|to|about|that|on)\b|\b(?:link|url)\b|\b(?:then|after that|and also|once you)\b|"
                    r"\b(?:compare|plan|organi[sz]e|figure out|work out|sort out|decide|recommend|which (?:one|is)|should i|best way|difference|pros and cons|explain why|"
                    r"the (?:one|thing) (?:i|we|you))\b", re.I)


def bigger(text: str) -> bool:
    return bool(BIGGER.search(text)) or len(text.split()) > 28


def wanted(text: str, routines=()) -> set[str] | None:
    """Names of the tools for this request, or None for all of them."""
    said = text.lower()
    if any(name in said for name in routines):
        return None         # a routine can use anything
    return ALWAYS.union(*(tools for words, tools in SOMETIMES if words.search(said)))
