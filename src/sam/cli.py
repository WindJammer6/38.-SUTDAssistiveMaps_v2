"""Chat with SAM in the terminal, no Telegram needed."""

import re
import sys

from sam.assistant import build_assistant
from sam.dialog import HELP, Reply


def show(reply: Reply) -> None:
    print(reply.text)
    for number, choice in enumerate(reply.choices, 1):
        print(f"  {number}. {choice.label}")
    if reply.ask_location:
        print("[in the terminal, type a location like: @1.3413,103.9638]")
    pin = reply.pin or reply.place
    if pin:
        print(f"[map pin: {pin.lat}, {pin.lng}]")
    print()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sam = build_assistant()
    if len(sys.argv) > 1:
        show(sam.answer(0, " ".join(sys.argv[1:])))
        return
    print(HELP + "\n\nPress Enter on an empty line to quit.\n")
    choices = ()
    while True:
        try:
            message = input("> ").strip()
        except EOFError:
            return
        if not message:
            return
        location = re.fullmatch(r"@(-?[\d.]+), *(-?[\d.]+)", message)
        if location:
            reply = sam.locate(float(location[1]), float(location[2]))
        elif message.isdigit() and 1 <= int(message) <= len(choices):
            reply = sam.pick(0, choices[int(message) - 1].data)
        else:
            reply = sam.answer(0, message)
        choices = reply.choices
        show(reply)


if __name__ == "__main__":
    main()
