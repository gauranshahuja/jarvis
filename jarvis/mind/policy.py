"""
One place that answers: "may this action run without asking me first?"

Two callers use it:
  - ui/phone.py : a command arrived from the phone
  - agent.py    : Claude wants to use one of his tools

Possible answers:
  ALLOW - run it straight away
  ASK   - stop and get a spoken "yes" first (no answer within 30s = no)
  DENY  - never run it from this caller

Claude reads web pages, files and the screen, and any of them may contain text
written to mislead him. So a command runs by itself only when it is KNOWN to do
nothing but read. The list of what deletes only decides how often he asks.
"""

import re

ALLOW, ASK, DENY = "allow", "ask", "deny"

# how many times "yes" must be said before something is deleted
ASK_CONFIRMATIONS = 2

# Commands that remove or wipe something: PowerShell, the Linux/Mac equivalents
# (other computers) and SQL. A missed one still asks, only once instead of twice.
_DELETES = re.compile(
    r"(?<![\w-])(remove-\w+|uninstall-\w+|clear-content|clear-recyclebin|"
    r"clear-disk|format-volume|format|diskpart|rmdir|erase|delete|del|rm|rd|ri|"
    r"shred|unlink|wipefs|mkfs[.\w]*|prune|truncate|"
    r"drop\s+(?:table|database|schema|user))"
    r"(?![\w-])|\.delete\(|\s-delete\b",
    re.IGNORECASE)

# ----- commands that only read ----------------------------------------------

_CMDLETS = set("""
    get-childitem get-item get-itemproperty get-content get-date get-process
    get-service get-computerinfo get-volume get-psdrive get-disk get-partition
    get-physicaldisk get-netadapter get-netipaddress get-netipconfiguration
    get-nettcpconnection get-hotfix get-location get-culture get-timezone
    get-startapps get-appxpackage get-ciminstance get-wmiobject get-winevent
    get-eventlog get-scheduledtask get-printer get-filehash get-acl get-random
    test-path resolve-path split-path join-path select-object where-object
    sort-object group-object measure-object select-string compare-object
    format-table format-list format-wide out-string convertto-json convertto-csv
    write-output""".split())
_SHORT = set("""ls dir gci gi gp gc cat type gps ps gsv gl pwd echo select where sort
    group measure ft fl fw sls whoami""".split())
# the same word must be harmless in PowerShell and in sh: the other computer
# may run either ("sort -o" writes a file in sh)
_ANYWHERE = {"ls", "cat", "ps", "pwd", "echo", "whoami", "df", "du", "uptime", "free", "uname"}

_PIECE = re.compile(r"""'[^']*'|"[^"]*"|[^'"]""")
_VARIABLE = re.compile(r"\$(?!env:(?:userprofile|appdata|localappdata|temp|username|"
                       r"computername|programfiles|programdata|windir|systemroot)\b"
                       r"|home\b|pwd\b)", re.IGNORECASE)
# -ComputerName, -CimSession and their short forms reach other computers
_REACHES_OUT = re.compile(r"(?<!\S)-(?!count\b|contains\b|class\b|classname\b|culture\b|"
                          r"casesensitive\b|ccontains\b|cmatch\b|clike\b|ceq\b)c\w*",
                          re.IGNORECASE)
# files and settings that hold secrets: reading them is worth a question
_SECRET = re.compile(r"password|passwd|secret|token|credential|api.?key|private|\.env\b|"
                     r"\.ssh|id_rsa|id_ed25519|\.pem\b|\.pfx\b|\.kdbx|\.git-credentials|"
                     r"\.aws|\.npmrc|\.netrc|login data|cookies|config\.json|connector\.json|"
                     r"voiceprint|wallet|(?<!\$)env:|hklm:.*\\(?:sam|security)\b|/etc/shadow",
                     re.IGNORECASE)


def only_reads(command, elsewhere=False):
    """True when the command certainly changes nothing and talks to nobody.
    Anything unusual is False: that costs one question, not a file."""
    c = command.strip()
    if not c or len(c) > 1000 or not c.isascii() or not c.isprintable():
        return False
    if "`" in c or "#" in c or "--%" in c or re.search(r"""\\['"]""", c):
        return False        # ways to end a quote or a line where we don't see it
    if re.search(r"[\\/]{2}", re.sub(r"""['"]""", "", c)):
        return False        # \\server\share, https://
    if _VARIABLE.search(c) or _SECRET.search(re.sub(r"""['"]""", "", c)):
        return False
    pieces = _PIECE.findall(c)
    if "".join(pieces) != c:
        return False        # a quote without its partner
    if any(p[0] == '"' and len(p) > 1 and "$(" in p for p in pieces):
        return False
    bare = "".join(p if len(p) == 1 else "\0" for p in pieces)
    if re.search(r"[&<>(){}\[\]@=!%]", bare) or _REACHES_OUT.search(bare):
        return False
    known = _CMDLETS | (_ANYWHERE if elsewhere else _SHORT)
    for part in re.split(r"[|;]", bare):
        words = part.split()
        if not words or words[0].lower() not in known:
            return False
    return True


# what is being attempted
REMOTE_COMMAND = "remote_command"   # text typed/spoken on the phone
AGENT_SKILL = "agent_skill"         # Claude calling one of the built-in skills
AGENT_SHELL = "agent_shell"         # Claude running a command on this PC
AGENT_DEVICE = "agent_device"       # ...or on another computer (connector.py)
AGENT_SCREEN = "agent_screen"       # Claude clicking and typing (screen.py)
AGENT_DELETE = "agent_delete"       # Claude about to delete on the screen
AGENT_CODE = "agent_code"           # Claude saving a skill he wrote (learn.py)
AGENT_KEEP = "agent_keep"           # Claude keeping a fact or a phrase for good


def decide(kind, text, remote=False, outside=False):
    """Return ALLOW, ASK or DENY for one action.

    kind    : one of the names above
    text    : the command, e.g. "open chrome", or the PowerShell line
    remote  : True when the request came in through the phone. The same rules
              hold there: the phone shows the question and sends the answer.
    outside : True once the conversation holds text from web pages, files, the
              screen or command output, which may not be the owner's wish
    """
    if kind in (AGENT_CODE, AGENT_DELETE):
        return ASK
    if kind in (AGENT_SHELL, AGENT_DEVICE):
        return ALLOW if only_reads(text, kind == AGENT_DEVICE) else ASK
    if kind == AGENT_KEEP:
        return ASK if outside else ALLOW
    return ALLOW


def times(kind, text):
    """How many yeses an ASK needs: more when it can't be undone."""
    deletes = kind == AGENT_DELETE or (kind in (AGENT_SHELL, AGENT_DEVICE)
                                       and _DELETES.search(text))
    return max(1, ASK_CONFIRMATIONS) if deletes else 1
