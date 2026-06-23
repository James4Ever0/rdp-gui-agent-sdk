# Aardwolf GUI Agent SDK

A lightweight Python SDK that wraps the [`aardwolf`](https://github.com/skelsec/aardwolf) RDP/VNC client library so that computer-use agents can connect to a remote Windows desktop, take screenshots, and send mouse/keyboard input.

The SDK presents a **synchronous, thread-safe API** (`AardwolfRDPClient`) while internally running the asyncio-based `aardwolf` connection in a background thread.

---

## Requirements

- **Python:** 3.8 or newer (tested on Python 3.12)
- A reachable Windows host with RDP enabled (or any target supported by `aardwolf`)
- Valid credentials for the remote machine

---

## Setup

1. **Create a virtual environment** (recommended):

   ```bash
   python -m venv venv
   source venv/bin/activate  # Linux/macOS
   # venv\Scripts\activate  # Windows
   ```

2. **Install dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

   `requirements.txt` contains:

   ```text
   aardwolf
   Pillow
   numpy
   opencv-python
   ```

3. **Set credentials for the remote host.**

   The examples embed credentials in the connection URL. Edit the URL before running:

   ```text
   rdp+ntlm-password://DOMAIN\username:password@192.168.1.100
   ```

   You can also pass `username`, `password`, and `domain` as separate arguments to `AardwolfRDPClient`.

---

## SDK Usage

```python
from sdk.aardwolf_agent import AardwolfRDPClient

client = AardwolfRDPClient(
    url="rdp+ntlm-password://DOMAIN\\username:password@192.168.1.100",
    width=1280,
    height=720,
    bpp=32,
    keyboard_layout="enus"
)

client.connect(timeout=15)

# Screenshot as an OpenCV-ready NumPy array (BGR)
frame = client.get_screenshot()

# Mouse and keyboard
client.mouse_move(100, 100)
client.mouse_click(640, 360, button="left")
client.type_string("Hello from agent!")
client.keyboard_press("enter")

# Type a command into a focused terminal
client.execute_command("ipconfig")

client.disconnect()
```

### Supported mouse buttons

- `"left"`
- `"right"`
- `"middle"`

### Supported special keys

`enter`, `return`, `tab`, `escape`, `esc`, `backspace`, `delete`, `up`, `down`, `left`, `right`, `home`, `end`, `pageup`, `pagedown`, `win`, `lwin`, `rwin`, `menu`, `apps`

Any other single character is sent as Unicode input.

---

## Examples

### `example.py` — Interactive OpenCV viewer

A minimal manual-control demo. It opens an OpenCV window showing the remote desktop and lets you drive the session with the keyboard:

- `q` — quit
- `c` — click the center of the screen
- `t` — type `"Hello from agent!"`
- `x` — run `ipconfig` (assumes a terminal is focused)
- `m` — move the mouse to `(100, 100)`

#### What to customize

- The connection URL and credentials at the top.
- The hotkeys and action logic inside the `while` loop.
- The screen resolution (`width`, `height`, `bpp`).
- Add more input helpers (drag, scroll, multi-key shortcuts).

### `multimodal_example.py` — Vision-LM agent loop

Connects the RDP client to the OpenAI vision API (`gpt-4o`). The model receives the current screenshot and returns a JSON action. The script parses the action and executes it on the remote desktop, looping until the model emits `{"action": "done"}`.

#### What to customize

- `OPENAI_API_KEY` environment variable must be set.
- `MODEL` name (currently `gpt-4o`).
- `SYSTEM_PROMPT` — change the allowed actions, tone, or task.
- `USER_PROMPT` — change the goal (currently checks whether "kimi k2.5 coding agent" has finished coding).
- The action set in `execute_action` — add `drag`, `scroll`, `hotkey`, `wait`, etc.
- The polling delay between iterations (`time.sleep(1.5)`).
- Swap the OpenAI backend for Anthropic, local LLM, or another vision provider by reimplementing `call_openai_vision`.

---

## Project Structure

```text
.
├── sdk/
│   └── aardwolf_agent.py   # Core SDK: AardwolfRDPClient
├── example.py              # Manual OpenCV control example
├── multimodal_example.py   # Vision-LM agent example
├── requirements.txt        # Python dependencies
└── README.md               # This file
```

---

## Completed Features

- [x] Synchronous `AardwolfRDPClient` wrapper around async `aardwolf`
- [x] Background asyncio event loop managed in a daemon thread
- [x] Real-time framebuffer reconstruction from partial or full video updates
- [x] Screenshot export as OpenCV-ready NumPy BGR array
- [x] Absolute mouse movement and clicking (`left`, `right`, `middle`)
- [x] Per-character Unicode typing with configurable delay
- [x] Single special-key presses via scancodes
- [x] `execute_command` helper for focused-terminal commands
- [x] Thread-safe framebuffer locking
- [x] NTLM-password URL support and explicit credential override
- [x] Interactive OpenCV example
- [x] Multimodal OpenAI vision agent loop example with JSON action protocol

---

## TODO / Roadmap

- [ ] Add mouse drag (press → move → release)
- [ ] Add mouse wheel/scroll support
- [ ] Add multi-key hotkey combinations (`ctrl+c`, `alt+tab`, `win+r`)
- [ ] Add clipboard get/set helpers
- [ ] Add text-to-clipboard paste fallback for long strings
- [ ] Add automatic reconnection on disconnect
- [ ] Add VNC connection URL support verification
- [ ] Add configuration file / CLI arguments instead of hard-coded values
- [ ] Add retry/back-off for LLM API calls
- [ ] Add action history / state logging for agent debugging
- [ ] Add example for Anthropic Claude vision API
- [ ] Add tests for the SDK
- [ ] Package the SDK with `pyproject.toml`

---

## Notes

- The SDK assumes the terminal is already focused when `execute_command` is called. You may need a preceding click action to focus the terminal.
- Coordinate values are in the configured screen resolution (`width`, `height`).
- The `keyboard_layout` string is passed through to `aardwolf` (e.g. `"enus"`, `"de"`).
- Video output is requested in PIL format and converted to BGR for OpenCV compatibility.
