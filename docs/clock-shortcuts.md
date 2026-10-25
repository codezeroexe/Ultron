# Timers and alarms in the Mac's Clock app

Ultron starts timers and alarms in the Clock app when two shortcuts exist; without them it uses its own timer (a
sound, a notification and a spoken line). Clock's Shortcuts actions can't be called by another app directly, so they
are wrapped in two shortcuts you make once in the Shortcuts app. The names must match exactly.

**Ultron Timer** (input: a number of seconds, as text)
1. Shortcuts > New Shortcut, name it `Ultron Timer`.
2. Add **Get Numbers from Input** (input: Shortcut Input).
3. Add Clock's **Start Timer**, duration: the number from step 2, in seconds.

**Ultron Alarm** (input: a time like `07:30`)
1. New Shortcut, name it `Ultron Alarm`.
2. Add Clock's **Create Alarm**, time: Shortcut Input.

Then "set a timer for 10 minutes" answers "Timer set for 10 minutes, in Clock." and Clock shows it in the menu bar.

Not checked on a Mac yet: the exact action names on your macOS version (Clock's actions arrived with the Ventura
Clock app), and whether Create Alarm needs a tap to confirm. "How much time is left" and "cancel the timer" only see
Ultron's own timers, not Clock's.
