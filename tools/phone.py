"""Connect your Android phone to JARVIS, once. Double-click tools\\phone.bat."""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jarvis.core import load_config, save_config  # noqa: E402
from jarvis.hands import android  # noqa: E402

DEBUGGING = """On the phone, once:
  1. Settings > About phone: tap "Build number" seven times.
  2. Settings > System > Developer options: switch on "USB debugging"
     (and "Wireless debugging" if you want to use Wi-Fi).
"""


def wait(seconds=60):
    end, told = time.time() + seconds, False
    while time.time() < end:
        found = android.phones()
        if any(state == "device" for _, state in found):
            return True
        if found and not told:
            told = True
            print('Unlock the phone and tap "Allow" where it asks about this computer.')
        time.sleep(1.5)
    return False


def address(question):
    while True:
        said = input(question).strip()
        if re.fullmatch(r"[\w.-]+:\d{2,5}", said):
            return said
        print("It looks like 192.168.1.20:37123")


def main():
    if not android.adb_path():
        sys.exit("Google's adb is missing. Install it with this command, then run this again:\n"
                 "  winget install Google.PlatformTools")
    print(DEBUGGING)
    if not wait(1):
        way = input("Connect by [1] USB cable or [2] Wi-Fi? ").strip()
        try:
            if way == "2":
                print('\nPhone: Developer options > Wireless debugging > "Pair device with pairing code".')
                where = address("Address and port shown there: ")
                code = input("Pairing code: ").strip()
                print(android.adb("pair", where, code, timeout=40).decode("utf-8", "replace").strip())
                print("\nNow the address on the Wireless debugging page itself (another port).")
                print(android.adb("connect", address("Address and port: "), timeout=40).decode("utf-8", "replace").strip())
            else:
                print("\nPlug the phone in.")
        except android.PhoneError as e:
            sys.exit(str(e))
        if not wait():
            sys.exit("No phone was found. Check the steps above and run this again.")
    if input("\nThe phone is connected. May JARVIS see and use it? [y/N] ").strip().lower() in ("y", "yes", "haan"):
        save_config({**load_config(), "phone_control": True})
        print('Done. Restart JARVIS and say "open WhatsApp on my phone".\n'
              "To take it back: switch it off in Settings, or switch off USB debugging on the phone.")


if __name__ == "__main__":
    main()
