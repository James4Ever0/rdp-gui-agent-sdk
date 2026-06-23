# sdk/aardwolf_agent.py
import asyncio
import queue
import threading
import traceback
from typing import Optional, Tuple
import numpy as np
from PIL import Image

from aardwolf import logger
from aardwolf.commons.factory import RDPConnectionFactory
from aardwolf.commons.iosettings import RDPIOSettings
from aardwolf.commons.queuedata import RDPDATATYPE
from aardwolf.commons.queuedata.keyboard import RDP_KEYBOARD_SCANCODE, RDP_KEYBOARD_UNICODE
from aardwolf.commons.queuedata.mouse import RDP_MOUSE
from aardwolf.commons.queuedata.constants import MOUSEBUTTON, VIDEO_FORMAT
from aardwolf.commons.target import RDPConnectionDialect
from aardwolf.keyboard import VK_MODIFIERS
from aardwolf.keyboard.layoutmanager import KeyboardLayoutManager
from aardwolf.utils.ducky import DuckyExecutorBase  # not used here


class AardwolfRDPClient:
    """
    Synchronous RDP/VNC client for computer‑use agents.
    Exposes methods to get screenshots, move/click mouse, send keys,
    type text, and execute shell commands (by typing into a terminal).
    """

    def __init__(
        self,
        url: str,
        username: str = None,
        password: str = None,
        domain: str = None,
        width: int = 1024,
        height: int = 768,
        bpp: int = 32,
        keyboard_layout: str = "enus"
    ):
        """
        :param url: e.g. "rdp://host" or "rdp+ntlm-password://user:pass@host"
                   Supports all aardwolf URL formats.
        :param username: optional, can be embedded in URL
        :param password: optional, can be embedded in URL
        :param domain: optional, for NTLM
        :param width, height: desired screen resolution
        :param bpp: bits per pixel (15,16,24,32)
        :param keyboard_layout: client keyboard layout (e.g. "enus", "de")
        """
        self.url = url
        self.username = username
        self.password = password
        self.domain = domain
        self.width = width
        self.height = height
        self.bpp = bpp
        self.keyboard_layout = keyboard_layout

        # Internal state
        self._iosettings = RDPIOSettings()
        self._iosettings.video_width = width
        self._iosettings.video_height = height
        self._iosettings.video_bpp_min = 15
        self._iosettings.video_bpp_max = bpp
        self._iosettings.video_out_format = VIDEO_FORMAT.PIL  # we get PIL images
        self._iosettings.client_keyboard = keyboard_layout

        # Framebuffer (full screen RGB image)
        self._framebuffer = Image.new("RGB", (width, height), color=0)
        self._fb_lock = threading.Lock()

        # Communication between main thread and async thread
        self._input_queue = queue.Queue()
        self._stop_event = threading.Event()
        self._connected_event = threading.Event()
        self._async_thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._conn = None  # aardwolf connection object

        # Will be set when async connection is ready
        self._is_ready = False

    def connect(self, timeout: float = 10.0) -> None:
        """Starts the connection and waits until the RDP session is ready."""
        if self._async_thread and self._async_thread.is_alive():
            raise RuntimeError("Client already connected")

        self._stop_event.clear()
        self._async_thread = threading.Thread(target=self._run_async, daemon=True)
        self._async_thread.start()

        # Wait for the connection to become ready
        if not self._connected_event.wait(timeout):
            self.disconnect()
            raise TimeoutError("Connection timeout")

    def disconnect(self) -> None:
        """Terminates the RDP session and stops the background thread."""
        self._stop_event.set()
        if self._loop and self._conn:
            asyncio.run_coroutine_threadsafe(self._conn.terminate(), self._loop)
        if self._async_thread and self._async_thread.is_alive():
            self._async_thread.join(timeout=2)
        self._is_ready = False

    def get_screenshot(self) -> np.ndarray:
        """
        Returns the current remote screen as a NumPy array (BGR format, ready for OpenCV).
        """
        with self._fb_lock:
            rgb = np.array(self._framebuffer)  # shape (H,W,3) RGB uint8
        # Convert RGB to BGR for OpenCV
        bgr = rgb[..., ::-1]
        return bgr

    # --- Mouse control -------------------------------------------------------
    def mouse_move(self, x: int, y: int) -> None:
        """Moves the mouse cursor to absolute screen coordinates."""
        self._send_mouse(x, y, MOUSEBUTTON.MOUSEBUTTON_HOVER, is_pressed=False)

    def mouse_click(self, x: int, y: int, button: str = "left") -> None:
        """
        Clicks at (x,y).
        button: "left", "right", "middle"
        """
        btn_map = {
            "left": MOUSEBUTTON.MOUSEBUTTON_LEFT,
            "right": MOUSEBUTTON.MOUSEBUTTON_RIGHT,
            "middle": MOUSEBUTTON.MOUSEBUTTON_MIDDLE
        }
        btn = btn_map.get(button.lower(), MOUSEBUTTON.MOUSEBUTTON_LEFT)
        # Press
        self._send_mouse(x, y, btn, is_pressed=True)
        # Release after a short delay (the event will be queued)
        # We simulate the release as a separate event.
        self._send_mouse(x, y, btn, is_pressed=False)

    def _send_mouse(self, x: int, y: int, button: int, is_pressed: bool) -> None:
        mi = RDP_MOUSE()
        mi.xPos = x
        mi.yPos = y
        mi.button = button
        mi.is_pressed = is_pressed
        self._input_queue.put(mi)

    # --- Keyboard control ----------------------------------------------------
    def keyboard_press(self, key: str) -> None:
        """
        Presses a single key (character or special key like "enter", "tab", "escape").
        For regular characters, uses Unicode input.
        For special keys, uses scancodes (simple mapping).
        """
        specials = {
            "enter": 0x1C, "return": 0x1C,
            "tab": 0x0F,
            "escape": 0x01, "esc": 0x01,
            "backspace": 0x0E,
            "delete": 0x53,
            "up": 0xC8, "down": 0xD0, "left": 0xCB, "right": 0xCD,
            "home": 0xC7, "end": 0xCF, "pageup": 0xC9, "pagedown": 0xD1,
            "win": 0x5B, "lwin": 0x5B, "rwin": 0x5C,
            "menu": 0x5D, "apps": 0x5D,
        }
        k = key.lower()
        if k in specials:
            # Use scancode
            ki = RDP_KEYBOARD_SCANCODE()
            ki.keyCode = specials[k]
            ki.is_pressed = True
            ki.modifiers = VK_MODIFIERS(0)
            self._input_queue.put(ki)
            # release
            ki2 = RDP_KEYBOARD_SCANCODE()
            ki2.keyCode = specials[k]
            ki2.is_pressed = False
            ki2.modifiers = VK_MODIFIERS(0)
            self._input_queue.put(ki2)
        else:
            # Unicode character
            # Press
            ki_down = RDP_KEYBOARD_UNICODE()
            ki_down.char = key
            ki_down.is_pressed = True
            self._input_queue.put(ki_down)
            # Release
            ki_up = RDP_KEYBOARD_UNICODE()
            ki_up.char = key
            ki_up.is_pressed = False
            self._input_queue.put(ki_up)

    def type_string(self, text: str, delay: float = 0.05) -> None:
        """Types a string character by character with a small delay between keys."""
        for ch in text:
            self.keyboard_press(ch)
            if delay > 0:
                threading.Event().wait(delay)

    def execute_command(self, command: str, delay: float = 1.0) -> None:
        """
        Types a command into the remote shell and presses Enter.
        Assumes the target terminal (cmd, PowerShell, etc.) already has focus.
        """
        self.type_string(command)
        self.keyboard_press("enter")
        threading.Event().wait(delay)  # allow command to start

    # --- Private async thread ------------------------------------------------
    def _run_async(self) -> None:
        """Runs the asyncio event loop and the aardwolf connection."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._async_connection())
        except Exception as e:
            logger.error(f"Async connection failed: {e}")
            traceback.print_exc()
        finally:
            self._loop.close()

    async def _async_connection(self) -> None:
        """The actual aardwolf connection coroutine."""
        # Build connection from URL, injecting credentials if provided
        # Simple approach: if username/password given, modify the URL or use factory.
        # For simplicity, we use the URL as given. The user can embed credentials.
        # Alternatively, we can construct a target/credential object.
        # We'll rely on aardwolf's URL parsing.
        target_url = self.url
        if self.username and self.password:
            # Insert credentials into the URL (simplistic, may break with domains)
            # Better: use RDPConnectionFactory.from_url and then set credentials.
            # Let's do it properly:
            pass  # handled below

        # Create iosettings with framebuffer callback
        # We need to override the video handling: aardwolf expects a callback.
        # Actually, we will receive video events from conn.ext_out_queue.
        # So we create the connection, then read from its queue.
        rdpurl = RDPConnectionFactory.from_url(target_url, self._iosettings)
        # If credentials where given separately, we can inject them into the target
        if self.username and self.password and hasattr(rdpurl, 'target'):
            rdpurl.target.credential.username = self.username
            rdpurl.target.credential.password = self.password
            if self.domain:
                rdpurl.target.credential.domain = self.domain

        self._conn = rdpurl.get_connection(self._iosettings)
        _, err = await self._conn.connect()
        if err:
            raise err

        # Start a task to forward input queue events -> conn.ext_in_queue
        input_task = asyncio.create_task(self._forward_inputs())

        # Main loop: process outgoing queue (video, clipboard, etc.)
        self._connected_event.set()  # signal that we are ready
        while not self._stop_event.is_set():
            try:
                data = await self._conn.ext_out_queue.get()
                if data is None:
                    break
                if data.type == RDPDATATYPE.VIDEO:
                    # data: x, y, width, height, data (PIL Image)
                    self._update_framebuffer(data.x, data.y, data.data)
                # Ignore other types (clipboard, etc.) for now
            except asyncio.CancelledError:
                break
            except Exception:
                traceback.print_exc()

        input_task.cancel()
        await self._conn.terminate()

    async def _forward_inputs(self) -> None:
        """Takes events from self._input_queue and sends them to conn.ext_in_queue."""
        while not self._stop_event.is_set():
            try:
                item = await asyncio.get_event_loop().run_in_executor(None, self._input_queue.get)
                if item is None:
                    break
                await self._conn.ext_in_queue.put(item)
            except asyncio.CancelledError:
                break
            except Exception:
                traceback.print_exc()

    def _update_framebuffer(self, x: int, y: int, img_pil: Image.Image) -> None:
        """
        Update the full framebuffer with a rectangular video update.
        img_pil is a PIL Image (RGB) of size (width, height) (the rectangle).
        """
        with self._fb_lock:
            if img_pil.size == (self.width, self.height):
                # Full screen update – replace entire buffer
                self._framebuffer = img_pil.copy()
            else:
                # Partial update – paste onto existing buffer
                self._framebuffer.paste(img_pil, (x, y))