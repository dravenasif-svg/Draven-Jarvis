"""Every tool of Jarvis: what the model is told about it, which steps need the user's yes, and how it runs.
The voice session, missions and workflows all go through call(); modules are loaded when a tool is first used."""
from actions.computer_settings import ACTIONS as PC_ACTIONS

import filesafe
import registry

DECLARATIONS = [
    {
        "name": "ask_claude",
        "description": (
            "Opens the Claude desktop app and asks it a question. "
            "Use this whenever the user wants to ask, tell or check something with Claude, "
            "e.g. 'open Claude and ask if we received any reply'. "
            "If the user names an existing chat or tab in Claude, put that name in chat. "
            "It sends the question, and Claude's reply is read out to the user when it arrives."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "question": {
                    "type": "STRING",
                    "description": "What to ask Claude, as a direct question keeping the user's meaning, e.g. 'Have we received any reply?'"
                },
                "chat": {
                    "type": "STRING",
                    "description": "Name of the existing Claude chat/tab, if the user named one, e.g. 'Holiday plans'. Empty for a new chat."
                }
            },
            "required": []
        }
    },
    {
        "name": "open_app",
        "description": (
            "Opens any application or folder on the Windows computer (also Downloads, Documents, Desktop, "
            "Pictures, Videos, Music). Use this whenever the user asks to open, launch, or start an app, "
            "program or folder. Websites go to browser_control. Never just say you opened it."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {
                    "type": "STRING",
                    "description": "Exact name of the application (e.g. 'WhatsApp', 'Chrome', 'Spotify')"
                }
            },
            "required": ["app_name"]
        }
    },
    {
        "name": "web_search",
        "description": "Searches the web for any information.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query":  {"type": "STRING", "description": "Search query"},
                "mode":   {"type": "STRING", "description": "search (default) or compare"},
                "items":  {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Items to compare"},
                "aspect": {"type": "STRING", "description": "price | specs | reviews"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "weather_report",
        "description": "Gives the weather report to user",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name"}
            },
            "required": ["city"]
        }
    },
    {
        "name": "send_message",
        "description": "Sends a text message via WhatsApp, Telegram, or other messaging platform.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "receiver":     {"type": "STRING", "description": "Recipient contact name"},
                "message_text": {"type": "STRING", "description": "The message to send"},
                "platform":     {"type": "STRING", "description": "Platform: WhatsApp, Telegram, etc."}
            },
            "required": ["receiver", "message_text", "platform"]
        }
    },
    {
        "name": "reminder",
        "description": "Sets a timed reminder using Windows Task Scheduler.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "date":    {"type": "STRING", "description": "Date in YYYY-MM-DD format"},
                "time":    {"type": "STRING", "description": "Time in HH:MM format (24h)"},
                "message": {"type": "STRING", "description": "Reminder message text"}
            },
            "required": ["date", "time", "message"]
        }
    },
    {
        "name": "youtube_video",
        "description": (
            "Controls YouTube. Use for: playing videos, summarizing a video's content, "
            "getting video info, or showing trending videos."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "play | summarize | get_info | trending (default: play)"},
                "query":  {"type": "STRING", "description": "Search query for play action"},
                "save":   {"type": "BOOLEAN", "description": "Save summary to Notepad (summarize only)"},
                "region": {"type": "STRING", "description": "Country code for trending e.g. TR, US"},
                "url":    {"type": "STRING", "description": "Video URL for get_info action"},
            },
            "required": []
        }
    },
    {
        "name": "screen_process",
        "description": (
            "Your eyes: lets you see the user's webcam or their screen. You see nothing without it. "
            "angle 'camera' for real things in front of the user: 'what is this', 'what am I holding', 'look at this', "
            "'read this', 'what does it say', 'how do I look', 'which one is better', 'what do you see', 'can you see me'. "
            "angle 'screen' for what is on the display: 'what's on my screen', this page, window, video or error. "
            "Each call sees only that moment. Call it again every time the user shows something else or "
            "something may have changed ('and this one?', 'now?', 'look again'), never answer that from the last picture."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "angle": {"type": "STRING", "description": "'camera' for the webcam, 'screen' for the display", "enum": ["camera", "screen"]},
                "text":  {"type": "STRING", "description": "The user's question about what is seen"}
            },
            "required": ["angle", "text"]
        }
    },
    {
        "name": "close_app",
        "description": (
            "Closes a program or window by name, like clicking its X. Use for every 'close ...' request, "
            "e.g. 'close Chrome', 'close WhatsApp', 'close this'. Not for closing Jarvis himself."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Program name, e.g. 'Chrome'. Empty for the window in front. 'all' for every open window."}
            },
            "required": []
        }
    },
    {
        "name": "move_item",
        "description": (
            "Really moves something to another place on the screen: an open window, a desktop icon, a panel on the camera "
            "window, or yourself. Use for every 'move / put / bring / drag ... to the center, left, corner' request, e.g. "
            "'move Chrome to the center', 'center this', 'bring everything to the middle', 'come to the center'. For a thing "
            "INSIDE an app or page (a picture, a clip, a layer), use operate_screen, which can drag."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name":  {"type": "STRING", "description": "What to move, e.g. 'Chrome', 'clock panel', 'Jarvis'. Empty for the window in front. 'all' for every open window."},
                "place": {"type": "STRING", "enum": ["center", "left", "right", "top", "bottom", "top left", "top right", "bottom left", "bottom right"]},
                "kind":  {"type": "STRING", "enum": ["window", "icon", "panel"], "description": "Only if the user said which it is"},
                "free_icons": {"type": "BOOLEAN", "description": "Only after this tool asked and the user said yes: turn off Auto arrange icons"}
            },
            "required": ["place"]
        }
    },
    {
        "name": "computer_settings",
        "description": (
            "Controls the computer: volume, brightness, window management, keyboard shortcuts, "
            "typing text on screen, closing a browser tab, fullscreen, dark mode, WiFi, restart, shutdown, "
            "scrolling, tab management, zoom, screenshots, lock screen, refresh/reload page. "
            "Use for ANY single computer control command.."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "enum": PC_ACTIONS, "description": "The action to perform"},
                "description": {"type": "STRING", "description": "Natural language description of what to do"},
                "value":       {"type": "STRING", "description": "Optional value: volume level, text to type, etc."}
            },
            "required": []
        }
    },
    {
        "name": "browser_control",
        "description": (
            "Opens a website or a web search in the user's own browser, where they are signed in. "
            "To click, read or type on a page, use operate_screen instead."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "go_to | search"},
                "url":    {"type": "STRING", "description": "Address for go_to, e.g. https://mail.google.com/mail/u/0/#starred"},
                "query":  {"type": "STRING", "description": "Words for search"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "operate_screen",
        "description": (
            "Operates the PC like a person: looks at the screen, clicks, types and scrolls in any app or "
            "website, step by step, until the task is done, then reports what it sees. Use it for anything "
            "inside an app or page, e.g. 'go to the status tab in WhatsApp', 'open the first email in Gmail "
            "and read it', 'play the second video', and whenever no other tool fits."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "goal": {"type": "STRING", "description": "The whole task in full, naming the app or site"},
                "approved_action": {
                    "type": "STRING",
                    "description": "Only after this tool asked for a yes and the user said yes: the step they approved"
                }
            },
            "required": ["goal"]
        }
    },
    {
        "name": "file_controller",
        "description": (
            "Files and folders: create, read, write, add to, edit, rename, move, copy, delete, search by name or inside files, "
            "sort a folder, summarize a document. 'Create folder Orders and write these orders into it' -> create_folder, "
            "then create_file with path 'desktop/Orders'. A name without a place means the desktop. "
            "Ask for the place only if it matters."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "enum": ["list", "create_file", "create_folder", "read", "summarize", "write", "append", "edit", "rename", "move", "copy", "delete", "find", "search_text", "organize", "organize_desktop", "largest", "disk_usage", "info"],
                                "description": "write replaces the whole file, append adds to its end, edit replaces old_text by content, find searches names, search_text searches inside files, organize sorts a folder by file type"},
                "path":        {"type": "STRING", "description": "Folder or file. May start with desktop, documents, downloads, pictures, music, videos or home, e.g. 'documents/Work/plan.docx'"},
                "name":        {"type": "STRING", "description": "File name inside path. For find: a part of the name"},
                "content":     {"type": "STRING", "description": "Text for create_file, write, append and edit; the words to look for in search_text"},
                "old_text":    {"type": "STRING", "description": "For edit: the exact text to replace"},
                "destination": {"type": "STRING", "description": "Destination folder for move and copy"},
                "new_name":    {"type": "STRING", "description": "New name for rename"},
                "extension":   {"type": "STRING", "description": "Only this file type, e.g. .pdf"},
                "count":       {"type": "INTEGER", "description": "How many results"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "desktop_control",
        "description": "Controls the desktop: wallpaper, organize, clean, list, stats.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "wallpaper | wallpaper_url | organize | clean | list | stats | task"},
                "path":   {"type": "STRING", "description": "Image path for wallpaper"},
                "url":    {"type": "STRING", "description": "Image URL for wallpaper_url"},
                "mode":   {"type": "STRING", "description": "by_type or by_date for organize"},
                "task":   {"type": "STRING", "description": "Natural language desktop task"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "code_helper",
        "description": "Writes, edits, explains, runs, or builds code files.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "write | edit | explain | run | build | auto (default: auto)"},
                "description": {"type": "STRING", "description": "What the code should do or what change to make"},
                "language":    {"type": "STRING", "description": "Programming language (default: python)"},
                "output_path": {"type": "STRING", "description": "Where to save the file"},
                "file_path":   {"type": "STRING", "description": "Path to existing file for edit/explain/run/build"},
                "code":        {"type": "STRING", "description": "Raw code string for explain"},
                "args":        {"type": "STRING", "description": "CLI arguments for run/build"},
                "timeout":     {"type": "INTEGER", "description": "Execution timeout in seconds (default: 30)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "mission",
        "description": (
            "Mission mode, for a goal that needs three or more steps with different tools, like 'prepare my editing workspace' or "
            "'research X and save it to a file'. plan makes a checklist and starts nothing: read the steps to the user briefly "
            "and ask if you may start. Never for a single action."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "enum": ["plan", "approve", "status", "pause", "resume", "cancel", "retry", "skip", "replan", "history"],
                           "description": "approve: the user agreed to the plan or to the step that is waiting. retry, skip, replan: after a step failed"},
                "goal":   {"type": "STRING", "description": "For plan: everything the user said about the goal"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "file_workspace",
        "description": (
            "YOUR OWN file window, for LOOKING at drives and folders without Windows Explorer: 'inspect drive I', 'open the CLIPFARM folder', "
            "'find my videos', 'show the largest files', 'what takes up the space'. It never changes anything; to change files use file_controller."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "enum": ["open", "inspect", "find", "largest", "storage", "explorer", "close"],
                           "description": "open a folder; inspect: content and sizes; find files; largest files; storage: what uses the space; explorer: show the folder in Windows Explorer, only if the user says Explorer"},
                "path":   {"type": "STRING", "description": "Drive ('I:'), folder, or only a folder's name. Empty: the folder shown now"},
                "name":   {"type": "STRING", "description": "For find: a part of the file name"},
                "type":   {"type": "STRING", "description": "For find and largest: videos, pictures, music, documents, archives, programs, code, or an ending like mp4"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "workshop",
        "description": (
            "Your workshop with a team of AI agents. build: a new program or game for the user ('build ONYX, a music player'). improve: a new "
            "ability for YOURSELF ('add this ability to yourself', 'learn how to do this', 'make a plugin for yourself', 'improve your brain'). "
            "scan: look on GitHub for abilities you do not have. Both build and improve first make a plan and start nothing: after their result "
            "say only that you are planning. Later you are told how it went."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "enum": ["open", "build", "improve", "approve", "cancel", "status", "scan", "stop_scan", "found", "implement",
                                                       "start_project", "abilities", "turn_on", "turn_off", "remove", "restore"],
                           "description": "approve: the user agreed to the plan, or to adding the tested ability. found: what the scan found. implement: build "
                                          "a found one. start_project: run a finished program. abilities: what was added to you"},
                "what":   {"type": "STRING", "description": "build and improve: everything the user said about it. Others: the name of the feature, project or ability"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "workflow",
        "description": "The user's saved routines ('run my editing setup', 'make a workflow that ...'). When the user names a saved routine, run it.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":  {"type": "STRING", "enum": ["run", "create", "edit", "show", "list", "delete", "save_mission"],
                            "description": "save_mission keeps the last mission as a workflow"},
                "name":    {"type": "STRING", "description": "Name of the routine"},
                "details": {"type": "STRING", "description": "create: what it should do, in order. edit: what to change"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "recall_memory",
        "description": "Search everything remembered and past conversations. Use it when the user asks what they told you, about an earlier talk, or about something from their life that you do not see in your instructions.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"about": {"type": "STRING", "description": "The words to look for"}},
            "required": ["about"]
        }
    },
    {
        "name": "app_control",
        "description": "Controls THIS assistant itself, not the PC: full HUD or desktop orb, identity (Jarvis or Vengeance), memory graph, settings, logs, diagnostics, camera and microphone check, memory use, standby, exit.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "enum": [], "description": "What to do"},
                "value":  {"type": "STRING", "description": "Only if the action needs one"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "computer_control",
        "description": "Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots, find elements on screen.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "type | smart_type | click | double_click | right_click | hotkey | press | scroll | move | copy | paste | screenshot | wait | clear_field | focus_window | screen_find | screen_click | random_data | user_data"},
                "text":        {"type": "STRING", "description": "Text to type or paste"},
                "x":           {"type": "INTEGER", "description": "X coordinate"},
                "y":           {"type": "INTEGER", "description": "Y coordinate"},
                "keys":        {"type": "STRING", "description": "Key combination e.g. 'ctrl+c'"},
                "key":         {"type": "STRING", "description": "Single key e.g. 'enter'"},
                "direction":   {"type": "STRING", "description": "up | down | left | right"},
                "amount":      {"type": "INTEGER", "description": "Scroll amount (default: 3)"},
                "seconds":     {"type": "NUMBER",  "description": "Seconds to wait"},
                "title":       {"type": "STRING",  "description": "Window title for focus_window"},
                "description": {"type": "STRING",  "description": "Element description for screen_find/screen_click"},
                "type":        {"type": "STRING",  "description": "Data type for random_data"},
                "field":       {"type": "STRING",  "description": "Field for user_data: name|email|city"},
                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},
                "path":        {"type": "STRING",  "description": "Save path for screenshot"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "game_updater",
        "description": (
            "THE ONLY tool for ANY Steam or Epic Games request. "
            "Use for: installing, downloading, updating games, listing installed games, "
            "checking download status, scheduling updates. "
            "ALWAYS call directly for any Steam/Epic/game request. "
            "NEVER use browser_control, or web_search for Steam/Epic."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":    {"type": "STRING",  "description": "update | install | list | download_status | schedule | cancel_schedule | schedule_status (default: update)"},
                "platform":  {"type": "STRING",  "description": "steam | epic | both (default: both)"},
                "game_name": {"type": "STRING",  "description": "Game name (partial match supported)"},
                "app_id":    {"type": "STRING",  "description": "Steam AppID for install (optional)"},
                "hour":      {"type": "INTEGER", "description": "Hour for scheduled update 0-23 (default: 3)"},
                "minute":    {"type": "INTEGER", "description": "Minute for scheduled update 0-59 (default: 0)"},
                "shutdown_when_done": {"type": "BOOLEAN", "description": "Shut down PC when download finishes"},
            },
            "required": []
        }
    },
    {
        "name": "flight_finder",
        "description": "Searches Google Flights and speaks the best options.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "origin":      {"type": "STRING",  "description": "Departure city or airport code"},
                "destination": {"type": "STRING",  "description": "Arrival city or airport code"},
                "date":        {"type": "STRING",  "description": "Departure date (any format)"},
                "return_date": {"type": "STRING",  "description": "Return date for round trips"},
                "passengers":  {"type": "INTEGER", "description": "Number of passengers (default: 1)"},
                "cabin":       {"type": "STRING",  "description": "economy | premium | business | first"},
                "save":        {"type": "BOOLEAN", "description": "Save results to Notepad"},
            },
            "required": ["origin", "destination", "date"]
        }
    },
    {
    "name": "file_processor",
    "description": (
        "Processes any file that the user has uploaded or dropped onto the interface. "
        "Use this when the user refers to an uploaded file and wants an action on it. "
        "Supports: images (describe/ocr/resize/compress/convert), "
        "PDFs (summarize/extract_text/to_word), "
        "Word docs & text files (summarize/fix/reformat/translate), "
        "CSV/Excel (analyze/stats/filter/sort/convert), "
        "JSON/XML (validate/format/analyze), "
        "code files (explain/review/fix/optimize/run/document/test), "
        "audio (transcribe/trim/convert/info), "
        "video (trim/extract_audio/extract_frame/compress/transcribe/info), "
        "archives (list/extract), "
        "presentations (summarize/extract_text). "
        "ALWAYS call this tool when a file has been uploaded and the user gives a command about it. "
        "If the user's command is ambiguous, pick the most logical action for that file type."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "file_path": {
                "type": "STRING",
                "description": "Full path to the uploaded file. Leave empty to use the currently uploaded file."
            },
            "action": {
                "type": "STRING",
                "description": (
                    "What to do with the file. Examples by type:\n"
                    "image: describe | ocr | resize | compress | convert | info\n"
                    "pdf: summarize | extract_text | to_word | info\n"
                    "docx/txt: summarize | fix | reformat | translate_hint | word_count | to_bullet\n"
                    "csv/excel: analyze | stats | filter | sort | convert | info\n"
                    "json: validate | format | analyze | to_csv\n"
                    "code: explain | review | fix | optimize | run | document | test\n"
                    "audio: transcribe | trim | convert | info\n"
                    "video: trim | extract_audio | extract_frame | compress | transcribe | info | convert\n"
                    "archive: list | extract\n"
                    "pptx: summarize | extract_text | analyze"
                )
            },
            "instruction": {
                "type": "STRING",
                "description": "Free-form instruction if action doesn't cover it. E.g. 'translate this to Turkish', 'find all email addresses'"
            },
            "format": {
                "type": "STRING",
                "description": "Target format for conversion. E.g. 'mp3', 'pdf', 'csv', 'png'"
            },
            "width":     {"type": "INTEGER", "description": "Target width for image resize"},
            "height":    {"type": "INTEGER", "description": "Target height for image resize"},
            "scale":     {"type": "NUMBER",  "description": "Scale factor for image resize (e.g. 0.5)"},
            "quality":   {"type": "INTEGER", "description": "Quality 1-100 for image/video compress"},
            "start":     {"type": "STRING",  "description": "Start time for trim: seconds or HH:MM:SS"},
            "end":       {"type": "STRING",  "description": "End time for trim: seconds or HH:MM:SS"},
            "timestamp": {"type": "STRING",  "description": "Timestamp for video frame extraction HH:MM:SS"},
            "column":    {"type": "STRING",  "description": "Column name for CSV filter/sort"},
            "value":     {"type": "STRING",  "description": "Filter value for CSV filter"},
            "condition": {"type": "STRING",  "description": "Filter condition: equals|contains|gt|lt"},
            "ascending": {"type": "BOOLEAN", "description": "Sort order for CSV sort (default: true)"},
            "save":      {"type": "BOOLEAN", "description": "Save result to file (default: true)"},
            "destination": {"type": "STRING", "description": "Output folder for archive extract"},
        },
        "required": []
    }
},
    {
    "name": "shutdown_jarvis",
    "description": (
        "Shuts down the assistant completely. "
        "Call this when the user expresses intent to end the conversation, "
        "close the assistant, say goodbye, or stop Jarvis. "
        "The user can say this in ANY language."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {},
    }
    },
    {
        "name": "change_screen",
        "description": (
            "Changes how YOUR OWN window (the Jarvis screen / interface / UI) looks. Version 1 = the original, old, "
            "default screen. Version 2 = the cyan dashboard. Version 3 = the dark blue core, the newest. "
            "Not for the wallpaper, monitors or other programs."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {"version": {"type": "STRING", "enum": ["1", "2", "3"]}},
            "required": ["version"]
        }
    },
    {
        "name": "weather_city",
        "description": (
            "Saves the user's city for the weather box on YOUR screen, when they say which city is theirs. "
            "For a one-time weather question use weather_report."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {"city": {"type": "STRING", "description": "City, or 'City, Country' if they said the country"}},
            "required": ["city"]
        }
    },
    {
        "name": "hand_control",
        "description": (
            "Turns the camera window with hand control on or off, or changes its view. view 'panels': big camera picture "
            "with floating Jarvis panels the user grabs and moves with their hands. view 'mouse': small picture, the hand "
            "moves the PC's mouse pointer, clicks, drags and scrolls. Leave view out if the user did not say which. For "
            "'camera on/off', 'finger control', 'hand control', 'show the panels', 'mouse mode'. NOT for looking at what the camera sees (that is screen_process)."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {"state": {"type": "STRING", "enum": ["on", "off"]},
                           "view": {"type": "STRING", "enum": ["panels", "mouse"]}},
            "required": ["state"]
        }
    },
    {
        "name": "intro_song",
        "description": "Turns the song that plays when YOU (Jarvis) start up on or off. Not for playing music.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"state": {"type": "STRING", "enum": ["on", "off"]}},
            "required": ["state"]
        }
    },
    {
        "name": "change_voice",
        "description": (
            "Changes YOUR OWN speaking voice. Use when the user dislikes your voice or asks for another: "
            "'default' = the original voice, no effect (also for 'go back', 'normal voice', 'I don't like this voice'), "
            "'butler' = deep, older British butler, 'computer' = that butler with the strong computer effect "
            "(also for 'the computer voice', 'the voice we saved'), 'light computer' = the same with a lighter effect, 'american' = deep American with dry humor. "
            "Separately, effect turns the electronic / computer / robot effect on or off on the voice in use. "
            "Not for the volume. "
            "Give only what the user asked to change."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "voice": {"type": "STRING", "enum": ["default", "butler", "computer", "light computer", "american"]},
                "effect": {"type": "STRING", "enum": ["on", "off"], "description": "Electronic computer effect"}
            },
            "required": []
        }
    },
    {
        "name": "save_memory",
        "description": (
            "Save an important personal fact about the user to long-term memory. "
            "Call this silently whenever the user reveals something worth remembering: "
            "name, age, city, job, preferences, hobbies, relationships, projects, or future plans. "
            "Do NOT call for: weather, reminders, searches, or one-time commands. "
            "Do NOT announce that you are saving — just call it silently. "
            "Values must be in English regardless of the conversation language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": (
                        "identity — name, age, birthday, city, job, language, nationality | "
                        "preferences — favorite food/color/music/film/game/sport, hobbies | "
                        "projects — active projects, goals, things being built | "
                        "relationships — friends, family, partner, colleagues | "
                        "wishes — future plans, things to buy, travel dreams | "
                        "notes — habits, schedule, anything else worth remembering"
                    )
                },
                "key":   {"type": "STRING", "description": "Short snake_case key (e.g. name, favorite_food, sister_name)"},
                "value": {"type": "STRING", "description": "Concise value in English (e.g. Fatih, pizza, older sister)"},
            },
            "required": ["category", "key", "value"]
        }
    },
]

registry.TOOLS = DECLARATIONS


def declarations() -> list[dict]:
    """With the application actions and the added abilities that exist right now."""
    import plugins
    for d in DECLARATIONS:
        if d["name"] == "app_control":
            d["parameters"]["properties"]["action"]["enum"] = sorted(registry.ACTIONS)
    return DECLARATIONS + plugins.declarations()


def risky_step(name: str, args: dict) -> str:
    """Describe an action that needs the user's spoken yes first, or return ''."""
    a = str(args.get("action", "")).lower().strip()
    if name == "send_message":
        return (f"send \"{args.get('message_text', '')}\" to {args.get('receiver', '')} "
                f"on {args.get('platform', 'WhatsApp')}")
    if name == "file_controller":
        return filesafe.needs_yes(args)
    if name == "mission" and a == "approve":
        import missions
        return missions.asking()
    if name == "workflow" and a == "delete":
        return f"delete the workflow {args.get('name', '')}"
    if name == "app_control":
        return registry.confirm(a, str(args.get("value") or ""))
    if name == "shutdown_jarvis":
        return "close me completely"
    if name == "desktop_control" and a in ("clean", "organize"):
        return "sort the files on the desktop into folders"
    if name == "computer_settings":
        text = f"{a} {args.get('description', '')}".lower()
        if any(w in text for w in ("shutdown", "shut down", "restart", "reboot", "power off", "turn off the computer")):
            return "shut down or restart the computer"
    if name == "operate_screen" and args.get("approved_action"):
        return f"{args['approved_action']}"
    if name == "workshop":
        import agents
        what = str(args.get("what") or "")
        return (agents.asking() if a == "approve" else agents.launch_ask(what) if a == "start_project" else f"take the added ability {what} out of me"
                if a == "remove" else f"put the earlier version of {what} back" if a == "restore" else "")
    if name not in _OWN:
        import plugins
        return plugins.asks(name)
    return ""


_OWN = {d["name"] for d in DECLARATIONS}


def failed(result: str) -> bool:
    """Did this tool say that it did not work?"""
    low = str(result).lower().lstrip()
    return low.startswith(("not done", "could not", "couldn't", "error", "failed", "tool '", "not found", "no such", "unknown",
                           "permission denied", "path not found", "source not found", "file not found", "i could not",
                           "problem", "cannot", "can't", "file controller error", "search error", "refused", "please "))


def call(name: str, args: dict, ui=None, speak=None, live=None, approved: bool = False) -> str:
    """Run one tool and wait for its answer. The caller has already asked for the user's yes if risky_step() wants one."""
    a = args
    if name == "open_app":
        from actions.open_app import open_app
        return open_app(parameters=a, response=None, player=ui) or f"Opened {a.get('app_name')}."
    if name == "ask_claude":
        from actions.ask_claude import ask_claude
        if live is None:
            return "NOT done: this only works while Jarvis is connected."
        return ask_claude(parameters=a, player=ui, on_event=live._claude_event) or "Done."
    if name == "weather_report":
        from actions.weather_report import weather_action
        return weather_action(parameters=a, player=ui) or "Weather delivered."
    if name == "browser_control":
        from actions.operate_screen import open_url, search_url
        act = str(a.get("action", "go_to")).lower()
        if act == "search":
            return open_url(search_url(a.get("query") or a.get("text") or ""))
        if act == "go_to" and a.get("url"):
            return open_url(a["url"])
        return "NOT done: browser_control only does go_to and search. Use operate_screen for this."
    if name == "operate_screen":
        from actions.operate_screen import operate_screen
        return operate_screen(parameters=a, player=ui) or "Done."
    if name == "file_controller":
        from actions.file_controller import file_controller
        return file_controller(parameters=a, player=ui, approved=approved) or "Done."
    if name == "send_message":
        from actions.send_message import send_message
        return send_message(parameters=a, response=None, player=ui, session_memory=None) or f"Message sent to {a.get('receiver')}."
    if name == "reminder":
        from actions.reminder import reminder
        return reminder(parameters=a, response=None, player=ui) or "Reminder set."
    if name == "youtube_video":
        from actions.youtube_video import youtube_video
        return youtube_video(parameters=a, response=None, player=ui) or "Done."
    if name == "file_processor":
        from actions.file_processor import file_processor
        if not a.get("file_path") and ui and ui.current_file:
            a["file_path"] = ui.current_file
        return file_processor(parameters=a, player=ui, speak=speak) or "Done."
    if name == "screen_process":
        from actions.operate_screen import look_at
        return look_at(a.get("text") or "", str(a.get("angle") or "screen").lower().strip())
    if name == "close_app":
        from actions.windows_apps import close_program
        r = close_program(a.get("name") or "")
        if ui:
            ui.write_log(f"[close] {r[:80]}")
        return r
    if name == "move_item":
        from actions.move_item import move_item
        r = move_item(str(a.get("name") or ""), str(a.get("place") or "center"), str(a.get("kind") or ""), a.get("free_icons") is True)
        if ui:
            ui.write_log(f"[move] {r[:80]}")
        return r
    if name == "computer_settings":
        from actions.computer_settings import computer_settings
        if approved:
            a["confirmed"] = "yes"  # the user has just said yes
        return computer_settings(parameters=a, response=None, player=ui) or "Done."
    if name == "desktop_control":
        from actions.desktop import desktop_control
        return desktop_control(parameters=a, player=ui) or "Done."
    if name == "code_helper":
        from actions.code_helper import code_helper
        return code_helper(parameters=a, player=ui, speak=speak) or "Done."
    if name == "dev_agent":
        import agents  # the old builder installed packages without asking; the agents do it safely
        agents.start(str(a.get("description") or ""))
        return "I am making a plan for it; nothing is started yet."
    if name == "web_search":
        from actions.web_search import web_search
        return web_search(parameters=a, player=ui) or "Done."
    if name == "computer_control":
        from actions.computer_control import computer_control
        return computer_control(parameters=a, player=ui) or "Done."
    if name == "game_updater":
        from actions.game_updater import game_updater
        return game_updater(parameters=a, player=ui, speak=speak) or "Done."
    if name == "flight_finder":
        from actions.flight_finder import flight_finder
        return flight_finder(parameters=a, player=ui) or "Done."
    if name == "change_screen":
        shown = ui.use_screen(a.get("version") or a.get("screen")) if ui else ""
        return f"Now showing {shown}." if shown else "NOT done: there are versions 1, 2 and 3. Ask which one."
    if name == "weather_city":
        import hud_data
        return hud_data.set_city(str(a.get("city") or ""))
    if name == "hand_control":
        import camera
        return camera.stop() if str(a.get("state", "")).lower().strip() == "off" else camera.start(a.get("view"))
    if name == "intro_song":
        import welcome
        on = str(a.get("state", "")).lower().strip() != "off"
        welcome.set_song(on)
        return f"The song when you open is now {'on' if on else 'off'}."
    if name == "mission":
        import missions
        return missions.tool(str(a.get("action") or "status").lower(), str(a.get("goal") or ""))
    if name == "workflow":
        import workflows
        return workflows.tool(str(a.get("action") or "list").lower(), str(a.get("name") or ""), str(a.get("details") or ""))
    if name == "recall_memory":
        from memory import graph
        return graph.recall(str(a.get("about") or ""))
    if name == "app_control":
        return registry.run(a.get("action"), a.get("value"))
    if name == "file_workspace":
        import filework
        return filework.tool(str(a.get("action") or "open").lower(), str(a.get("path") or ""), str(a.get("name") or ""), str(a.get("type") or ""), ui)
    if name == "workshop":
        import workshop
        return workshop.tool(str(a.get("action") or "status").lower(), str(a.get("what") or ""))
    import plugins
    if plugins.owner(name):
        return plugins.call(name, a)
    return f"NOT done: there is no tool called {name}."
