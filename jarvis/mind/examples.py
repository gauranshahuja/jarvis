"""
Sentences with a known right answer. The tests use them, and so does every skill
he learns: it may not take over any of these.
"""

COMMANDS = {
    "open chrome": "open app", "please open the calculator": "open app", "chrome kholo": "open app",
    "volume up": "volume & media", "turn the volume up": "volume & media", "volume up by 10": "volume & media",
    "play music": "volume & media", "next song": "volume & media", "awaaz badhao": "volume & media",
    "what time is it": "time & date", "what is the time": "time & date", "tell me the time": "time & date",
    "what is today's date": "time & date", "what day is it": "time & date", "kitne baje hain": "time & date",
    "how is the weather today": "weather", "weather": "weather",
    "set a timer for 5 minutes": "timer", "remind me in 10 minutes to call mom": "timer", "5 minute ka timer lagao": "timer",
    "take a note buy milk": "notes", "read my notes": "notes",
    "what is 15 percent of 2000": "calculator", "12 times 12": "calculator",
    "search for cheap flights": "web search", "youtube lofi music": "web search", "play believer on youtube": "web search",
    "take a screenshot": "screenshot", "minimize the window": "window control", "show desktop": "window control",
    "battery": "system report", "how much battery do i have": "system report", "system status": "system report",
    "how much have i spent": "budget", "show yourself": "hologram", "open the hologram": "hologram",
    "desktop par aao": "desktop_mode", "live on the desktop": "desktop_mode", "leave the desktop": "desktop_mode",
    "tell me a joke": "chat", "how are you": "chat", "thank you so much": "chat", "speak hindi": "language",
    "lock the computer": "system", "restart the computer": "system", "flip a coin": "games", "type hello world": "dictation",
    "say that again": "repeat",
    "chrome khol do": "open app", "awaaz kam kar do": "volume & media", "gaana band karo": "volume & media",
    "computer band karo": "system", "screenshot le lo": "screenshot", "paanch minute ka timer laga do": "timer",
    "12 guna 12 kitna hota hai": "calculator", "doodh laana note karo": "notes", "google par sasti flight search karo": "web search",
    "window chhoti karo": "window control", "ek chutkula sunao": "chat", "hindi mein bolo": "language", "फिर से बोलो": "repeat",
    "wake me up at seven": "alarm", "subah saat baje jagana": "alarm", "close chrome": "close app",
    "chrome band karo": "close app", "weather in mumbai": "city weather", "brightness kam karo": "brightness",
    "daily briefing": "briefing", "speak slower": "voice speed", "override protocol": "secret",
}
CONVERSATION = [
    "find out what the latest stable version of kicad is right now", "please delete the file old notes txt for me",
    "can you explain how a battery works", "who won the match yesterday", "write a python script that renames my photos",
    "tell me about the history of delhi", "is my laptop running slow because of memory",
    "remind my brother about the meeting by email", "i am feeling a bit low today", "how do i start a small business",
    "what should i cook tonight", "open the invoice from last week and read me the total", "what time is it in london",
    "will it rain in mumbai tomorrow", "who is the next president", "what is the best time to visit goa",
    "restart nginx on ubuntu", "how do i lock a pdf", "why is the date palm called that", "tell me something interesting",
    "do you think i should run every day", "what did newton say about light", "set up a meeting for tomorrow",
    "how much does a tesla cost", "play a game with me", "mujhe ek kahani sunao",
    "chrome band karne se kya hoga", "computer kaise band hota hai", "mumbai ka mausam kaisa rahega",
    "meri awaaz kaisi hai", "mujhe ek timer ke baare mein batao",
    "what is the exit poll result", "search for cheap flights to goa and tell me the lowest price", "start learning my habits", "what are the pros minus the cons",
]
