"""Run the read-only tools once on this Mac and print what Ultron would say (0.8 to 0.8.2). Nothing is changed.
The first run triggers macOS's permission prompts (Calendar, Reminders, Contacts, Automation for Mail): allow them.
For the prompts to name Ultron, run it from the app's backend; from Terminal they name Terminal.
    uv run python try_tools.py            everything
    uv run python try_tools.py weather    only tools whose name contains "weather" """
import sys
import time

import mac_actions as M
import tools  # registers

CHECKS = [("wifi", "status"), ("bluetooth", "status"), ("nightshift", "status"), ("keylight", "status"),
          ("battery", "check"), ("calendar", "today"), ("calendar", "next"), ("calendar", "free"), ("reminders", ""),
          ("mail", "unread"), ("files", "recent week pdf"), ("weather", "now"), ("weather", "today"), ("weather", "tomorrow"),
          ("weather", "week"), ("news", ""), ("news", "technology"), ("calc", "15 percent of 80"), ("convert", "5 miles to km"),
          ("define", "serendipity"), ("clipboard", ""), ("timer", "status"),
          ("messages", "new"), ("proactive", "status")]  # 0.18: messages needs Full Disk Access for Ultron
only = sys.argv[1] if len(sys.argv) > 1 else ""
fails = 0
for action, value in CHECKS:
    if only not in action:
        continue
    t = time.time()
    said = M.run(action, value)
    bad = any(w in said.lower() for w in ("failed", "can't", "isn't available", "no calendar access", "not built"))
    fails += bad
    print(f"{'!!' if bad else 'ok'} {action} {value}".ljust(32) + f"{time.time() - t:5.1f}s  {said}")
print(f"\n{fails} problem{'s' * (fails != 1)}." if fails else "\nAll answered.")
