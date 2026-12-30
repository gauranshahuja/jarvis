"""
Commands said in Hindi, turned into the English command they stand for, so that
every skill understands both.

As in router.py, the WHOLE sentence has to be the command: "chrome band karne se
kya hoga" is conversation and is left as it is.
"""

import re
import unicodedata

from jarvis.ears.hindi import Hindi

# polite words before and after a command
_BEFORE = r"(?:(?:jarvis|please|zara|jara|thoda|ji|sir|yaar|bhai|abhi|ab|accha|achha|suno|mera|meri|mere|mujhe|hamein|humein) )*"
_AFTER = r"(?: (?:please|zara|jara|na|ji|sir|yaar|bhai|abhi|toh))*"

# "... karo"
_DO = r"(?:karo|kar do|kardo|kar de|kar dijiye|kar dena|kar|karna|kijiye|kariye|karen|karein|do|de do)"
_ON = rf"(?:(?:chalu|shuru|on|start) {_DO}|chalao|chala do|lagao|laga do|kholo|khol do|kholdo|khol|kholiye|dikhao|dikha do)"
_OPEN = rf"(?:kholo|khol do|kholdo|khol|kholiye|khol dijiye|(?:chalu|open|start) {_DO}|chalao|chala do)"
_OFF = rf"(?:(?:band|bandh|off) {_DO}|hatao|hata do|rok do|roko)"
_TELL = r"(?:batao|bata do|bataiye|batana|sunao|suna do|padho|padh do|dikhao)"
_PC = r"(?:computer|laptop|pc|system)"
_SOUND = r"(?:awaaz|avaaz|awaz|aawaz|volume|sound)"
_SONG = r"(?:gaana|gana|gaane|music|song|video)"
_UP = rf"(?:badhao|badha do|badhaiye|(?:tez|zyada|jyada|unchi|oonchi|up) {_DO})"
_DOWN = rf"(?:ghatao|ghata do|(?:kam|dheemi|dheema|dheere|halki|down|neeche|niche) {_DO})"
_N = r"(\d+(?:\.\d+)?)"
_SUM = r"(?: (?:kitna|kitne|kya)(?: (?:hota|hua|hote|hoga))?(?: (?:hai|hain))?| (?:batao|bata do))?"

# a time of day: "subah saadhe 7", "shaam ko 6"
_PART = r"(?:(?:kal )?(?P<part>subah|savere|dopahar|shaam|sham|raat)(?: (?:ko|ke|mein|me))? )?"
_CLOCK = r"(?P<half>saadhe |sadhe )?(?P<h>\d{1,2}|[a-z]+)(?:[:.](?P<m>\d\d))?"


def _alarm(m, usual):
    hour = int(m["h"]) if m["h"].isdigit() else _NUMBERS.get(m["h"])
    if hour is None:
        return m[0]
    minute = m["m"] or ("30" if m["half"] else "00")
    part = {"subah": "am", "savere": "am", "dopahar": "pm", "shaam": "pm", "sham": "pm",
            "raat": "at night"}.get(m["part"], usual)
    return f"set alarm for {hour}:{minute} {part}".strip()


# (what is said, the English command). The first that fits the whole sentence wins.
_RULES = [
    # sound and music
    (rf"{_SOUND} (?:ko )?{_N} {_UP}", r"volume up by \1"),
    (rf"{_SOUND} (?:ko )?{_N} {_DOWN}", r"volume down by \1"),
    (rf"{_SOUND} (?:ko )?(?:aur )?{_UP}", "volume up"),
    (rf"{_SOUND} (?:ko )?(?:aur )?{_DOWN}", "volume down"),
    (rf"{_SOUND} (?:ko )?(?:{_OFF}|mute {_DO})|mute {_DO}", "mute"),
    (rf"{_SOUND} (?:ko )?(?:chalu|unmute|on) {_DO}|unmute {_DO}", "unmute"),
    (rf"(?:agla|agle|next|doosra|dusra) {_SONG}(?: (?:{_ON}|bajao|sunao))?", "next song"),
    (rf"(?:pichhla|pichla|pichle|previous) {_SONG}(?: (?:{_ON}|bajao|sunao))?", "previous song"),
    (rf"(?:koi |ek )?{_SONG} (?:{_ON}|bajao|baja do|sunao|suna do)", "play music"),
    (rf"{_SONG} (?:ko )?(?:{_OFF}|pause {_DO})", "pause music"),
    # the PC
    (rf"{_PC} (?:ko )?(?:(?:band|bandh|shutdown|shut down|off) {_DO})", "shut down computer"),
    (rf"(?:{_PC} (?:ko )?)?(?:restart {_DO}|dobara (?:chalu|start) {_DO})", "restart computer"),
    (rf"(?:(?:{_PC}|screen) (?:ko )?)?lock {_DO}", "lock computer"),
    (rf"(?:sign out|log out|log off) {_DO}", "sign out"),
    # windows
    (rf"(?:(?:ye|yeh|is) )?(?:window|app) (?:ko )?(?:{_OFF}|close {_DO})", "close window"),
    (rf"(?:(?:ye|yeh|is) )?(?:window )?(?:ko )?(?:minimi[sz]e|chhot[ai]|chot[ai]) {_DO}", "minimize window"),
    (rf"(?:(?:ye|yeh|is) )?(?:window )?(?:ko )?(?:maximi[sz]e|bad[ai]) {_DO}", "maximize window"),
    (rf"desktop (?:dikhao|dikha do)", "show desktop"),
    (rf"(?:window|app) (?:badlo|badal do|switch {_DO})", "switch window"),
    (rf"screenshot (?:lo|le lo|lelo|{_DO}|khincho|kheencho|nikalo)", "take a screenshot"),
    # timers and reminders
    (rf"(?:(?:sabhi|sab|saare) )?(?:timer|reminder)s? (?:{_OFF}|cancel {_DO})", "cancel timers"),
    (rf"(.+? (?:hour|minute|second)s?) (?:(?:ka |ke liye )timer(?: (?:{_ON}|set {_DO}|{_DO}))?|timer (?:{_ON}|set {_DO}|{_DO}))", r"set a timer for \1"),
    (rf"timer (.+? (?:hour|minute|second)s?) (?:ka |ke liye )?(?:{_ON}|set {_DO}|{_DO})", r"set a timer for \1"),
    (r"(.+? (?:hour|minute|second)s?) (?:baad|bad|mein) (?:mujhe )?(?:(.+?) )??(?:ki |ke liye )?yaad (?:dilana|dila dena|dilao|dila do|karana|kara dena)",
     lambda m: f"remind me in {m[1]}" + (f" to {m[2]}" if m[2] else "")),
    # sums
    (rf"{_N} (?:aur|jama|plus) {_N}(?: (?:jodo|jod do))?{_SUM}", r"\1 plus \2"),
    (rf"{_N} (?:mein|me) se {_N} (?:ghatao|ghata do|nikalo|minus {_DO}){_SUM}", r"\1 minus \2"),
    (rf"{_N} (?:ghata|minus) {_N}{_SUM}", r"\1 minus \2"),
    (rf"{_N} (?:guna|multiply|into) {_N}{_SUM}", r"\1 times \2"),
    (rf"{_N} (?:ko )?{_N} se (?:bhag|bhaag|divide) (?:do|{_DO}){_SUM}", r"\1 divided by \2"),
    (rf"{_N} (?:bhag|bhaag|divided by) {_N}{_SUM}", r"\1 divided by \2"),
    (rf"{_N} ka {_N} (?:percent|pratishat){_SUM}", r"\2 percent of \1"),
    (rf"{_N} ka (?:square root|vargmool|varg mool){_SUM}", r"square root of \1"),
    # notes, typing, searching
    (rf"(?:(?:mere|meri) )?notes? (?:{_TELL})", "read my notes"),
    (rf"(?:ek )?note (?:karo|kar lo|likho|likh lo|kar do) (?:ki )?(.+)", r"take a note \1"),
    (rf"(.+?) (?:ko )?note (?:karo|kar lo|kar do|likho|likh lo)", r"take a note \1"),
    (r"yaad (?:rakho|rakhna|rakh lo) (?:ki )?(.+)", r"remember that \1"),
    (r"(.+?) type (?:karo|kar do|kardo|kar dijiye|kijiye|kariye)", r"type \1"),
    (rf"youtube (?:par|pe|per|mein|me) (.+?) (?:{_ON}|bajao|search {_DO}|dhoondo|dhundo|khojo)", r"search youtube for \1"),
    (rf"(.+?) youtube (?:par|pe|per|mein|me) (?:{_ON}|bajao|search {_DO}|dhoondo|dhundo|khojo)", r"search youtube for \1"),
    (rf"google (?:par|pe|per|mein|me) (.+?) (?:search {_DO}|dhoondo|dhundo|khojo)", r"search google for \1"),
    (rf"wikipedia (?:par|pe|per|mein|me) (.+?) (?:search {_DO}|dhoondo|dhundo|khojo|dikhao)", r"wikipedia \1"),
    (rf"(.+?) (?:google )?search {_DO}", r"search for \1"),
    # questions
    (rf"(?:(?:time|samay) (?:kya|kitna)(?: (?:hua|ho raha))?(?: hai)?|(?:kya|kitna) (?:time|samay) (?:hua|ho raha)(?: hai)?|(?:time|samay) {_TELL}|kitne baje(?: hain| hai)?)", "what time is it"),
    (r"(?:aaj )?(?:ki |kya )?(?:date|tareekh|tarikh)(?: (?:kya|batao))?(?: hai)?|aaj (?:kya )?(?:date|tareekh|tarikh)(?: hai)?", "what is the date"),
    (r"(?:aaj )?(?:kaun sa|konsa|kaunsa) din(?: hai)?(?: aaj)?", "what day is it"),
    (rf"(?:aaj )?(?:ka )?mausam(?: (?:kaisa|kya))?(?: hai)?(?: {_TELL})?", "weather"),
    (rf"battery (?:kitni|kitna)(?: (?:hai|bachi hai|bachi))?|battery {_TELL}", "battery"),
    (rf"{_PC} (?:(?:ka )?(?:haal|status|report)(?: {_TELL})?|kaisa (?:hai|chal raha hai))", "system status"),
    (rf"(?:ek |koi )?(?:chutkula|joke) (?:{_TELL})", "tell me a joke"),
    (r"(?:tum |aap )?kya (?:kya )?kar (?:sakte|sakta) (?:ho|hain|hai)", "what can you do"),
    (r"main kaun (?:hoon|hu|hun)|(?:mujhe )?pehchano(?: mujhe)?", "who am i"),
    (r"(?:maine )?(?:kya )?(?:kya )?(?:poocha|pucha)(?: tha)?|(?:maine )?kya (?:poocha|pucha) tha", "what did i ask"),
    (r"(?:kitna kharcha(?: hua)?(?: hai)?|kitne paise kharch hue(?: hain)?)", "how much have i spent"),
    # games
    (r"(?:ek )?(?:sikka|coin) (?:uchalo|uchaalo|uchhalo|uchal do|phenko)", "flip a coin"),
    (r"(?:ek )?(?:dice|pasa|paasa) (?:phenko|fenko|phek do|roll karo)", "roll a dice"),
    (rf"{_N} (?:se|aur) {_N} ke (?:beech|bich)(?: (?:mein|me))?(?: (?:koi|ek))? number {_TELL}", r"pick a number between \1 and \2"),
    (rf"(?:koi |ek )?number {_TELL}", "pick a number"),
    # how he talks
    (rf"(?:phir se|fir se|dobara) (?:bolo|kaho|boliye|batao)|kya (?:kaha|bola)(?: tha)?", "say that again"),
    (r"(?:thoda )?(?:aur )?(?:tez|jaldi) (?:bolo|boliye)", "speak faster"),
    (r"(?:thoda )?(?:aur )?(?:dheere|dhire|aaram se) (?:bolo|boliye)", "speak slower"),
    (rf"(?:normal|saamanya) (?:speed|raftaar)(?: (?:mein|me) bolo)?", "normal speed"),
    (r"(?:chup|shant|shaant) (?:raho|rahiye|ho jao)", "be quiet"),
    (r"(?:mujhse )?baat (?:karo|kijiye)", "talk to me"),
    (rf"(?:ab )?hindi (?:mein|me) (?:bolo|boliye|baat {_DO})", "speak hindi"),
    (rf"(?:ab )?(?:english|angrezi|angreji) (?:mein|me) (?:bolo|boliye|baat {_DO})", "speak english"),
    # his screens
    (rf"hologram (?:{_ON})", "open hologram"),
    (rf"(?:jadoo|jaadu|magic)(?: mode)? (?:{_ON})", "magic mode"),
    (rf"(?:haath|hath) se (?:mouse|control)(?: (?:{_ON}))?", "hand tracking"),
    (rf"(?:aankh|aankhon|ankh) se (?:mouse|control)(?: (?:{_ON}))?", "eye control"),
    (rf"desktop mode (?:{_ON})", "desktop mode on"),
    (rf"desktop mode (?:{_OFF})", "desktop mode off"),
    # alarms
    (rf"{_PART}{_CLOCK} (?:baje )?(?:(?:mujhe )?(?:jagana|jaga dena|jagao|jaga do|uthana|utha dena|uthao|utha do))", lambda m: _alarm(m, "am")),
    (rf"{_PART}{_CLOCK} baje (?:ka |ke liye )?alarm (?:{_ON}|set {_DO}|{_DO})", lambda m: _alarm(m, "")),
    (rf"(?:(?:sabhi|sab|saare) )?alarms? (?:{_OFF}|cancel {_DO})", "cancel alarms"),
    # screen, weather elsewhere, briefing
    (rf"(?:brightness|roshni) (?:ko )?{_N}(?: percent)?(?: (?:{_DO}|set {_DO}))", r"set brightness to \1"),
    (rf"(?:brightness|roshni) (?:ko )?(?:aur )?{_UP}", "brightness up"),
    (rf"(?:brightness|roshni) (?:ko )?(?:aur )?{_DOWN}", "brightness down"),
    (rf"(?!(?:aaj|kal|parso|yahan) )([a-z]+(?: [a-z]+)?) (?:ka|ke|mein|me) mausam(?: (?:(?:kaisa|kya) hai|{_TELL}))", r"weather in \1"),
    (rf"(?:aaj ka (?:haal|briefing)|(?:daily )?briefing)(?: {_TELL}| do| de do)?", "daily briefing"),
    # a program to close: after every other "band karo"
    (rf"(.+?) (?:ko )?(?:(?:band|bandh|close) {_DO})", r"close \1"),
    # any program, last, so that "gaana chalu karo" is not an app
    (rf"(.+?) (?:ko )?{_OPEN}", r"open \1"),
]
_RULES = [(re.compile(rf"{_BEFORE}(?:{said}){_AFTER}"), english) for said, english in _RULES]

# Hindi numbers, only where a number is meant: "ek chutkula" stays as it is
_NUMBERS = {w: n for n, words in enumerate(
    "|ek|do|teen|char chaar|paanch panch|chhah chhe cheh|saat|aath|nau|das dus|gyarah|barah|terah|chaudah|"
    "pandrah|solah|satrah|atharah|unnis|bees".split("|")) for w in words.split()}
_NUMBERS.update({"pachees": 25, "pachis": 25, "tees": 30, "chalis": 40, "chalees": 40, "paintalis": 45,
                 "pachas": 50, "pachaas": 50, "saath": 60, "sau": 100, "hazaar": 1000, "hazar": 1000})
_AFTER_NUMBER = r"(?= (?:ghant|hour|minat|minute|min\b|second|sec\b|percent|pratishat|guna|jama|plus|minus|ghata\b|bhag|bhaag|aur \d))"
_UNITS = ((r"\b(?:ghanta|ghante|ghanton)\b", "hour"), (r"\b(?:minat|minton)\b", "minute"))


def _numbers(text):
    text = re.sub(r"\b(?:aadha|adha|aadhe) (?=ghant|minute)", "half an ", text)
    text = re.sub(r"\b(dedh|derh|dhai|dhaai) (ghant\w+|hour|minute)",
                  lambda m: f"{1 if m[1].startswith('de') else 2} and a half {m[2]}", text)
    names = "|".join(_NUMBERS)
    text = re.sub(rf"\b({names})(?= (?:aur|se) (?:{names}|\d+)\b)", lambda m: str(_NUMBERS[m[1]]), text)
    for _ in range(2):          # both sides of "do guna teen"
        text = re.sub(rf"\b({names}){_AFTER_NUMBER}", lambda m: str(_NUMBERS[m[1]]), text)
        text = re.sub(rf"(\d (?:aur|jama|plus|minus|guna|bhag|se) |\d (?:ka|ko|mein se) )({names})\b",
                      lambda m: m[1] + str(_NUMBERS[m[2]]), text)
    for pattern, unit in _UNITS:
        text = re.sub(pattern, unit, text)
    return text


def romanise(text):
    """Devanagari, as typed on the phone, in the Roman letters used here."""
    if not re.search("[\u0900-\u097f]", text):
        return text
    hindi = Hindi.__new__(Hindi)        # its spelling rules, without the speech model
    hindi.learn(sorted(WORDS, key=len))         # the longer spelling wins: gaana
    text = unicodedata.normalize("NFC", text).replace("।", " ")
    return hindi.roman(text)


def translate(text):
    """The English command for a Hindi one; any other sentence comes back as it was."""
    said = _numbers(text)
    for pattern, english in _RULES:
        m = pattern.fullmatch(said)
        if m:
            return english(m) if callable(english) else m.expand(english)
    return text


# every word used above, so that the Hindi recogniser spells them the same way
WORDS = {w for p, _ in _RULES for w in re.findall(r"(?<![\\?])\b[a-z]{2,}\b", p.pattern)} | set(_NUMBERS)
