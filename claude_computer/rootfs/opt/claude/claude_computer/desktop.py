"""The computer toolset: Claude sees the X desktop through screenshots and acts on it with xdotool."""

from __future__ import annotations

import asyncio
import base64
import io
import os
from typing import Any, Callable

from anthropic.tools import ToolError
from anthropic.tools.computer import (
    BetaAsyncAbstractComputerToolset20260801,
    BetaComputerCursorPositionResult,
    BetaScreenshotResult,
    BetaToolsetCallContext,
)
from PIL import Image, ImageChops, ImageGrab

KEY_ALIASES = {
    "enter": "Return",
    "return": "Return",
    "kp_enter": "KP_Enter",
    "esc": "Escape",
    "escape": "Escape",
    "backspace": "BackSpace",
    "back_space": "BackSpace",
    "del": "Delete",
    "delete": "Delete",
    "tab": "Tab",
    "space": "space",
    "spacebar": "space",
    "home": "Home",
    "end": "End",
    "insert": "Insert",
    "pageup": "Prior",
    "page_up": "Prior",
    "prior": "Prior",
    "pagedown": "Next",
    "page_down": "Next",
    "next": "Next",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "arrowup": "Up",
    "arrowdown": "Down",
    "arrowleft": "Left",
    "arrowright": "Right",
    "ctrl": "ctrl",
    "control": "ctrl",
    "alt": "alt",
    "option": "alt",
    "altgr": "ISO_Level3_Shift",
    "shift": "shift",
    "cmd": "super",
    "command": "super",
    "meta": "super",
    "super": "super",
    "win": "super",
    "windows": "super",
    "capslock": "Caps_Lock",
    "caps_lock": "Caps_Lock",
    "printscreen": "Print",
    "print": "Print",
    "menu": "Menu",
    "plus": "plus",
    "minus": "minus",
}
MODIFIERS = {"ctrl", "alt", "shift", "super", "ISO_Level3_Shift"}
SCROLL_BUTTONS = {"up": "4", "down": "5", "left": "6", "right": "7"}
SETTLE = 0.35


def xdo_key(name: str) -> str:
    stripped = name.strip()
    if not stripped:
        raise ToolError("Empty key name.")
    alias = KEY_ALIASES.get(stripped.lower())
    if alias:
        return alias
    if len(stripped) == 2 and stripped[0] in "fF" and stripped[1].isdigit():
        return stripped.upper()
    if len(stripped) == 3 and stripped[0] in "fF" and stripped[1:].isdigit():
        return stripped.upper()
    return stripped


def xdo_chord(text: str) -> str:
    parts = [part for part in text.replace(" ", "").split("+") if part != ""]
    if text.strip() == "+":
        parts = ["plus"]
    if not parts:
        raise ToolError("Empty key chord.")
    return "+".join(xdo_key(part) for part in parts)


def modifier_keys(text: str | None) -> list[str]:
    if not text:
        return []
    keys = []
    for part in text.replace(" ", "").split("+"):
        if not part:
            continue
        key = xdo_key(part)
        if key not in MODIFIERS:
            raise ToolError(f"'{part}' is not a modifier key (use shift, ctrl, alt or super).")
        keys.append(key)
    return keys


class XdoDesktop(BetaAsyncAbstractComputerToolset20260801):
    """Driver for `computer_toolset_20260801` on an X display (Xvfb)."""

    def __init__(
        self,
        *,
        display: str,
        width: int,
        height: int,
        on_capture: Callable[[bytes], None] | None = None,
        **options: Any,
    ) -> None:
        super().__init__(**options)
        self.display = display
        self.width = width
        self.height = height
        self.on_capture = on_capture
        self._env = {**os.environ, "DISPLAY": display}

    # -- helpers -----------------------------------------------------------
    async def _xdo(self, *args: str) -> str:
        process = await asyncio.create_subprocess_exec(
            "xdotool",
            *args,
            env=self._env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(process.communicate(), timeout=30)
        except asyncio.TimeoutError:
            process.kill()
            raise ToolError("The desktop did not respond in time.") from None
        if process.returncode != 0:
            raise ToolError("The desktop rejected the input action.")
        return out.decode(errors="replace")

    def _point(self, coordinate: list[int] | None, label: str = "coordinate") -> tuple[int, int]:
        if coordinate is None or len(coordinate) != 2:
            raise ToolError(f"{label} must be [x, y].")
        x, y = int(coordinate[0]), int(coordinate[1])
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ToolError(f"[{x}, {y}] is outside the {self.width}x{self.height} screenshot.")
        return x, y

    async def _move(self, coordinate: list[int] | None) -> None:
        if coordinate is not None:
            x, y = self._point(coordinate)
            await self._xdo("mousemove", "--sync", str(x), str(y))

    async def _with_modifiers(self, text: str | None, *args: str) -> None:
        mods = modifier_keys(text)
        for key in mods:
            await self._xdo("keydown", key)
        try:
            await self._xdo(*args)
        finally:
            for key in reversed(mods):
                await self._xdo("keyup", key)

    def _grab(self) -> Image.Image:
        image = ImageGrab.grab(xdisplay=self.display)
        if image.mode != "RGB":
            image = image.convert("RGB")
        if image.size != (self.width, self.height):
            image = image.resize((self.width, self.height))
        return image

    async def capture_jpeg(self, quality: int = 80, region: tuple[int, int, int, int] | None = None) -> bytes:
        image = await asyncio.to_thread(self._grab)
        if region is not None:
            image = image.crop(region)
        buffer = io.BytesIO()
        await asyncio.to_thread(image.save, buffer, "JPEG", quality=quality, optimize=True)
        return buffer.getvalue()

    async def active_window(self) -> str:
        """Title of the focused window, a cheap hint of what is on the screen."""
        try:
            return " ".join((await self._xdo("getactivewindow", "getwindowname")).split())
        except Exception:
            return ""

    def _thumb(self) -> Image.Image:
        return ImageGrab.grab(xdisplay=self.display).convert("L").resize((160, 100), Image.BILINEAR)

    async def wait_stable(self, timeout: float = 2.5, interval: float = 0.25) -> bool:
        """Waits until the screen stops changing (a blinking caret or a ticking clock does not count)."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        try:
            previous = await asyncio.to_thread(self._thumb)
            while loop.time() < deadline:
                await asyncio.sleep(interval)
                current = await asyncio.to_thread(self._thumb)
                changed = ImageChops.difference(current, previous).point(lambda v: 255 if v > 24 else 0).histogram()[255]
                if changed <= 12:
                    return True
                previous = current
        except Exception:
            return False
        return False

    async def _click(self, coordinate: list[int] | None, text: str | None, button: str, repeat: int) -> None:
        await self._move(coordinate)
        args = ["click"]
        if repeat > 1:
            args += ["--repeat", str(repeat), "--delay", "90"]
        args.append(button)
        await self._with_modifiers(text, *args)
        await asyncio.sleep(SETTLE)

    # -- members -----------------------------------------------------------
    async def screenshot(self, context: BetaToolsetCallContext, input: Any) -> BetaScreenshotResult:
        try:
            data = await self.capture_jpeg()
        except Exception:
            raise ToolError("Failed to capture the screen.") from None
        if self.on_capture:
            self.on_capture(data)
        return BetaScreenshotResult(data=base64.b64encode(data).decode(), media_type="image/jpeg")

    async def zoom(self, context: BetaToolsetCallContext, input: Any) -> BetaScreenshotResult:
        region = list(input.region or [])
        if len(region) != 4:
            raise ToolError("region must be [x0, y0, x1, y1].")
        x0, y0, x1, y1 = (int(v) for v in region)
        if not (0 <= x0 < x1 <= self.width and 0 <= y0 < y1 <= self.height):
            raise ToolError(f"region must lie within the {self.width}x{self.height} screenshot with x0<x1 and y0<y1.")
        image = await asyncio.to_thread(self._grab)
        crop = image.crop((x0, y0, x1, y1))
        scale = min(self.width / crop.width, self.height / crop.height)
        size = (max(1, int(crop.width * scale)), max(1, int(crop.height * scale)))
        crop = crop.resize(size, Image.LANCZOS)
        buffer = io.BytesIO()
        crop.save(buffer, "PNG", optimize=True)
        return BetaScreenshotResult(data=base64.b64encode(buffer.getvalue()).decode(), media_type="image/png")

    async def cursor_position(self, context: BetaToolsetCallContext, input: Any) -> BetaComputerCursorPositionResult:
        out = await self._xdo("getmouselocation", "--shell")
        values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        return BetaComputerCursorPositionResult(x=int(values.get("X", 0)), y=int(values.get("Y", 0)))

    async def mouse_move(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._move(input.coordinate)

    async def left_mouse_down(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._xdo("mousedown", "1")

    async def left_mouse_up(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._xdo("mouseup", "1")
        await asyncio.sleep(SETTLE)

    async def left_click(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._click(input.coordinate, input.text, "1", 1)

    async def right_click(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._click(input.coordinate, input.text, "3", 1)

    async def middle_click(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._click(input.coordinate, input.text, "2", 1)

    async def double_click(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._click(input.coordinate, input.text, "1", 2)

    async def triple_click(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self._click(input.coordinate, input.text, "1", 3)

    async def left_click_drag(self, context: BetaToolsetCallContext, input: Any) -> None:
        sx, sy = self._point(input.start_coordinate, "start_coordinate")
        ex, ey = self._point(input.coordinate)
        mods = modifier_keys(input.text)
        for key in mods:
            await self._xdo("keydown", key)
        try:
            await self._xdo("mousemove", "--sync", str(sx), str(sy))
            await self._xdo("mousedown", "1")
            steps = 8
            for step in range(1, steps + 1):
                x = sx + (ex - sx) * step // steps
                y = sy + (ey - sy) * step // steps
                await self._xdo("mousemove", "--sync", str(x), str(y))
                await asyncio.sleep(0.02)
            await self._xdo("mouseup", "1")
        finally:
            for key in reversed(mods):
                await self._xdo("keyup", key)
        await asyncio.sleep(SETTLE)

    async def scroll(self, context: BetaToolsetCallContext, input: Any) -> None:
        direction = str(input.scroll_direction)
        button = SCROLL_BUTTONS.get(direction)
        if button is None:
            raise ToolError("scroll_direction must be up, down, left or right.")
        amount = int(input.scroll_amount or 3)
        if not 1 <= amount <= 50:
            raise ToolError("scroll_amount must be between 1 and 50.")
        await self._move(input.coordinate)
        await self._with_modifiers(input.text, "click", "--repeat", str(amount), "--delay", "40", button)
        await asyncio.sleep(SETTLE)

    async def type(self, context: BetaToolsetCallContext, input: Any) -> None:
        text = input.text or ""
        for start in range(0, len(text), 60):
            chunk = text[start : start + 60]
            await self._xdo("type", "--delay", "12", "--", chunk)
        await asyncio.sleep(0.15)

    async def key(self, context: BetaToolsetCallContext, input: Any) -> None:
        repeat = int(input.repeat or 1)
        if not 1 <= repeat <= 100:
            raise ToolError("repeat must be between 1 and 100.")
        text = input.text or ""
        chords = [xdo_chord(part) for part in text.split(" ") if part.strip()] if text.strip() else ["space"]
        args = ["key", "--delay", "60"]
        if repeat > 1:
            args += ["--repeat", str(repeat)]
        await self._xdo(*args, *chords)
        await asyncio.sleep(SETTLE)

    async def hold_key(self, context: BetaToolsetCallContext, input: Any) -> None:
        duration = float(input.duration)
        if not 0 <= duration <= 300:
            raise ToolError("duration must be between 0 and 300 seconds.")
        keys = xdo_chord(input.text).split("+")
        for key in keys:
            await self._xdo("keydown", key)
        try:
            await asyncio.sleep(duration)
        finally:
            for key in reversed(keys):
                await self._xdo("keyup", key)

    async def wait(self, context: BetaToolsetCallContext, input: Any) -> None:
        duration = float(input.duration)
        if not 0 <= duration <= 300:
            raise ToolError("duration must be between 0 and 300 seconds.")
        await asyncio.sleep(duration)
