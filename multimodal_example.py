import os
import json
import time
import base64
import requests
import numpy as np
from io import BytesIO
from PIL import Image

# Import the SDK we built earlier
from sdk.aardwolf_agent import AardwolfRDPClient

# ----------------------------------------------------------------------
# OpenAI API configuration
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("Please set OPENAI_API_KEY environment variable")

OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"
MODEL = "gpt-4o"  # or "gpt-4-turbo" with vision

# ----------------------------------------------------------------------
# System prompt that instructs the agent to output JSON actions
SYSTEM_PROMPT = """
You are a computer control agent. You have access to a remote desktop.
You can perform the following actions by responding with a JSON object:

- Mouse click: {"action": "click", "x": <int>, "y": <int>, "button": "left|right|middle"}
- Mouse move: {"action": "move", "x": <int>, "y": <int>}
- Type text: {"action": "type", "text": "<string>"}
- Press a special key: {"action": "key", "key": "enter|tab|escape|backspace|delete|up|down|left|right|home|end|pageup|pagedown|win|menu"}
- Execute a shell command (assumes a terminal is focused): {"action": "command", "cmd": "<shell command>"}
- Report completion: {"action": "done", "message": "<optional reason>"}

When you see the remote screen, your goal is to check whether "kimi k2.5 coding agent" has completed coding.
You must examine the screen (look for signs of completion, e.g. a success message, a "finished" indicator, or a closed window).
Use the appropriate actions to navigate, inspect, and finally respond with a "done" action when you are certain.

Always output ONLY the JSON object, no extra text.
"""

USER_PROMPT = "Check if kimi k2.5 coding agent has completed coding. Current screen:"

# ----------------------------------------------------------------------
def capture_screenshot_base64(client: AardwolfRDPClient) -> str:
    """Get current screenshot as base64 JPEG string."""
    bgr = client.get_screenshot()          # numpy array (H,W,3) BGR
    rgb = bgr[..., ::-1]                   # convert to RGB for PIL
    pil_img = Image.fromarray(rgb)
    buffer = BytesIO()
    pil_img.save(buffer, format="JPEG", quality=85)
    img_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
    return f"data:image/jpeg;base64,{img_b64}"

def call_openai_vision(image_base64: str) -> dict:
    """Send image + text to OpenAI and parse the JSON response."""
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": USER_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {"url": image_base64, "detail": "high"}
                    }
                ]
            }
        ],
        "temperature": 0.2,
        "max_tokens": 300,
        "response_format": {"type": "json_object"}  # enforce JSON output
    }
    response = requests.post(OPENAI_API_URL, headers=headers, json=payload)
    response.raise_for_status()
    data = response.json()
    content = data["choices"][0]["message"]["content"]
    # Parse JSON
    try:
        action = json.loads(content)
    except json.JSONDecodeError:
        raise ValueError(f"Agent did not return valid JSON: {content}")
    return action

def execute_action(client: AardwolfRDPClient, action: dict) -> None:
    """Execute the parsed action on the remote desktop."""
    action_type = action.get("action")
    if not action_type:
        print("No action field in response:", action)
        return

    if action_type == "click":
        x = action.get("x")
        y = action.get("y")
        button = action.get("button", "left")
        if x is None or y is None:
            print("Missing coordinates for click")
            return
        client.mouse_move(x, y)
        time.sleep(0.1)
        client.mouse_click(x, y, button)
        print(f"Clicked at ({x},{y}) with {button} button")

    elif action_type == "move":
        x = action.get("x")
        y = action.get("y")
        if x is None or y is None:
            print("Missing coordinates for move")
            return
        client.mouse_move(x, y)
        print(f"Moved mouse to ({x},{y})")

    elif action_type == "type":
        text = action.get("text", "")
        if text:
            client.type_string(text)
            print(f"Typed: {text}")
        else:
            print("Empty type action")

    elif action_type == "key":
        key = action.get("key", "").lower()
        if key:
            client.keyboard_press(key)
            print(f"Pressed key: {key}")
        else:
            print("Empty key action")

    elif action_type == "command":
        cmd = action.get("cmd", "")
        if cmd:
            client.execute_command(cmd)
            print(f"Executed command: {cmd}")
        else:
            print("Empty command action")

    elif action_type == "done":
        message = action.get("message", "Task completed")
        print(f"Agent reports done: {message}")
        # We'll break the loop externally

    else:
        print(f"Unknown action type: {action_type}")

# ----------------------------------------------------------------------
def main():
    # Initialize the RDP client – adjust URL and credentials to your environment
    client = AardwolfRDPClient(
        url="rdp+ntlm-password://DOMAIN\\username:password@192.168.1.100",
        width=1280,
        height=720,
        bpp=32
    )
    try:
        client.connect(timeout=20)
        print("Connected to remote desktop")

        iteration = 0
        while True:
            iteration += 1
            print(f"\n--- Iteration {iteration} ---")

            # 1. Capture screenshot
            img_b64 = capture_screenshot_base64(client)

            # 2. Ask the agent
            try:
                action = call_openai_vision(img_b64)
                print("Agent response:", json.dumps(action, indent=2))
            except Exception as e:
                print(f"OpenAI call failed: {e}")
                time.sleep(2)
                continue

            # 3. Execute the action
            try:
                execute_action(client, action)
            except Exception as e:
                print(f"Action execution failed: {e}")
                time.sleep(2)
                continue

            # 4. If the agent says done, break the loop
            if action.get("action") == "done":
                print("Agent finished the task. Exiting.")
                break

            # 5. Wait a little before next iteration to let screen settle
            time.sleep(1.5)

    except KeyboardInterrupt:
        print("\nInterrupted by user")
    finally:
        client.disconnect()
        print("Disconnected")

if __name__ == "__main__":
    main()