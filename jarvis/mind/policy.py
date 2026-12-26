"""
One place that answers: "may this action run without asking me first?"

Two callers use it:
  - bridge.py : a raw command arrived from the phone / another device
  - agent.py  : Claude wants to run one of the skills, or a PowerShell command

Possible answers:
  ALLOW - run it straight away
  ASK   - stop and get a spoken "yes" first (no answer within 30s = no)
  DENY  - never run it from this caller
"""

import re

ALLOW, ASK, DENY = "allow", "ask", "deny"

# how many times "yes" must be said before an ASK action runs
ASK_CONFIRMATIONS = 2

# Commands that remove or wipe something: PowerShell, the Linux/Mac equivalents
# (other computers) and SQL. Matched as whole command words,
# so "Format-Table" or "Get-Model" do not trip it. A false match only costs an
# extra question; a missed one deletes without asking, so the list leans wide.
_DELETES = re.compile(
    r"(?<![\w-])(remove-\w+|uninstall-\w+|clear-content|clear-recyclebin|"
    r"clear-disk|format-volume|format|diskpart|rmdir|erase|delete|del|rm|rd|ri|"
    r"shred|unlink|wipefs|mkfs[.\w]*|prune|truncate|"
    r"drop\s+(?:table|database|schema|user))"
    r"(?![\w-])|\.delete\(|\s-delete\b",
    re.IGNORECASE)

# what is being attempted
REMOTE_COMMAND = "remote_command"   # text typed/spoken on the phone
AGENT_SKILL = "agent_skill"         # Claude calling one of the 24 skills
AGENT_SHELL = "agent_shell"         # Claude running a command, here or on
                                    # another computer (connector.py)
AGENT_SCREEN = "agent_screen"       # Claude clicking and typing (screen.py)
AGENT_DELETE = "agent_delete"       # Claude about to delete on the screen
AGENT_CODE = "agent_code"           # Claude saving a skill he wrote (learn.py)


def decide(kind, text, remote=False):
    """Return ALLOW, ASK or DENY for one action.

    kind   : one of the names above
    text   : the lowercased command, e.g. "open chrome", "shutdown",
             or the PowerShell line for AGENT_SHELL
    remote : True when the request came in through the phone bridge
             (you are probably not sitting at the laptop)
    """
    # Owner's rule: no restrictions. JARVIS does whatever he is told, from
    # the laptop or the phone. Two exceptions: anything that deletes needs a
    # spoken "yes" twice (ASK_CONFIRMATIONS), and a skill Claude wrote needs one
    # before its code is run or kept, because nothing checks what it does.
    if kind == AGENT_CODE:
        return ASK
    if kind == AGENT_DELETE or (kind == AGENT_SHELL and _DELETES.search(text)):
        return ASK
    return ALLOW
