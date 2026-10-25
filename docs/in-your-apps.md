# Ultron in your other apps (0.17)

Three ways to reach Ultron without saying anything first: the right-click **Services** menu on selected text,
**`ultron://` links**, and **writing help** on the text you have selected. Timers and alarms in the Clock app
are in [clock-shortcuts.md](clock-shortcuts.md).

Text that comes in this way (selected text, a link) is treated as data, not as you speaking. Ultron answers about
it, but nothing in it can run a command, start a unit or answer an approval: if Ultron's reply wants to change
anything, it asks you first every time, and "Always allow" doesn't skip that.

## Services: "Ask Ultron About This" and "Remind Me About This"

Select text in any app (Safari, Mail, Notes, a PDF...), right-click, and pick **Services > Ask Ultron About This**.
The orb comes up and Ultron says what the text is or means, or answers the question in it. **Remind Me About
This** adds a reminder titled with the text's first line (no due time; say "remind me..." for that).

To turn them on, or give them a keyboard shortcut:

1. Run `mac/build.sh` and start Ultron once (the build registers the services with macOS).
2. Open **System Settings > Keyboard > Keyboard Shortcuts... > Services**, then **Text**.
3. Tick **Ask Ultron About This** and **Remind Me About This**. Double-click on the right of one to give it a
   shortcut, for example ⌃⌥ A.

If they don't show up: log out and back in, or run `/System/Library/CoreServices/pbs -update`. Ultron has to be
running for them to answer (macOS starts it if it isn't, and the request waits for it to be ready).

## `ultron://` links

| Link | What it does |
|---|---|
| `ultron://ask?text=What%20is%20a%20quasar` | Ultron answers the text, as a question from a link |
| `ultron://brief` | Ultron gives your briefing (read-only) |
| `ultron://show` | Opens the full view (the mic stays as it was) |
| `ultron://routine/<name>` | Asks you first, then runs that routine, e.g. `ultron://routine/weather` |

Use them from anywhere a link works: a note, a bookmark, a Finder alias, the Terminal (`open "ultron://brief"`),
or a Shortcut's **Open URLs** action. To send a file, put its text in an `ask` link, or select the text and use
the Services menu.

Any web page can contain an `ultron://` link, so links are kept harmless: the browser asks you before opening
Ultron, a link's text is data and can't run anything on its own, a routine from a link always asks first, links
can't add reminders, and only one link every 3 seconds gets through.

## Writing help on selected text

Select text in any app and say:

- "make this shorter", "shorten this"
- "fix the grammar", "fix the spelling in this", "proofread this"
- "make this more formal", "make this more casual"
- "simplify this", "rewrite this", "rephrase the selection"

The local model rewrites it and Ultron says "Done, it's on the clipboard." Paste it where you want it, or say
"replace the selection" (or "put it in place") and Ultron types it over your selection, after asking you.

The selection is read through Accessibility (Ultron needs it in System Settings > Privacy and Security >
Accessibility). Some apps (many web and Electron apps) don't share their selection; Ultron then says so, and you
copy the text and say the same thing about the clipboard: "make the clipboard shorter", "fix the grammar on the
clipboard", "rewrite the clipboard".

## Not built

- **Share sheet.** A share extension is a separate app-extension bundle (`.appex`) with its own Info.plist, linked
  as an extension, sandboxed and signed with entitlements, which `mac/build.sh` (Command Line Tools, no Xcode
  project) can't make reliably. The Services menu covers selected text, and links cover the rest.
- Shortcuts and Spotlight actions, and a Raycast extension: left out of 0.17.
- Not tried on a Mac yet: the Services entries, the link handler, and `ultronctl selection` were written without a
  compiler.
