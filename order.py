import re
import time
from typing import NamedTuple

import cv2
import keyboard

import ocr
import textmatch
import vision
import winutil
from config import (DEBUG, MENU, SYRUPS, ORDER, FRAME_DIFF_THRESHOLD, DIALOGUE_KEY,
                    PROMPT_TEXT, ORDER_PATTERN, SYRUP_PATTERN, ORDER_END, SYRUP_DRINKS)

winutil.set_dpi_aware()  # screen pixels match win32 coordinates 1:1

# Overlay status tags (second argument of the on_status callback). None = running normally.
STATUS_PAUSED = "PAUSED"
STATUS_UNFOCUSED = "UNFOCUSED"
STATUS_NOT_FOUND = "NOT FOUND"
STATUS_ERROR = "ERROR"

get_roblox_client_rect = winutil.get_game_rect

# Boxes are placed inside the Roblox client viewport (Roblox UI "scale" values):
# anchor, position and size are all fractions of the window.
# dialogue text box
DLG_ANCHOR, DLG_POS, DLG_SIZE = (0.5, 1.0), (0.5, 0.875), (0.54, 0.173)   # down to just above the prompt
# (upscale, share of the box height kept) to try until the order is complete. The full box is needed when the
# text sits low; cutting the bottom off helps when the panel's edge there confuses the OCR.
DLG_OCR_PASSES = ((1.5, 1), (2, 1), (3, 1), (1.5, 0.925), (2, 0.925))
# "click to continue" prompt strip (text from config.PROMPT_TEXT)
PROMPT_ANCHOR, PROMPT_POS, PROMPT_SIZE = (0.5, 0.0), (0.5, 0.876), (0.2, 0.04)
PROMPT_OCR_SCALES = (2.5, 4)   # the second is only tried if the first does not match
PROMPT_DEBUG = DEBUG
PROMPT_CUTOFF = 0.47
POLL_MS = 50

# Per dialogue (while the "click to continue" prompt stays on screen):
READ_TRIES = 3             # OCR attempts that find no new text before the order counts as fully typed
READ_GAP = 0.25            # seconds between those attempts
REREAD_GAP = 1.0           # seconds between further attempts while an incomplete order is left open
CLOSE_TRIES = 3            # key presses to close the dialogue; a re-press happens only if the prompt is still there
CLOSE_GAP = 0.4            # seconds to wait for the dialogue to close before pressing again
DIALOGUE_KEY_HOLD = 0.1    # seconds the key is held; a same-frame tap can be missed by Roblox


def _box(window, anchor, pos, size):
    """Screen-space region of a UI box given in fractions of the client viewport."""
    pw, ph = window["width"], window["height"]
    bw, bh = int(pw * size[0]), int(ph * size[1])
    return {
        "left": int(window["left"] + pw * pos[0] - bw * anchor[0]),
        "top": int(window["top"] + ph * pos[1] - bh * anchor[1]),
        "width": bw,
        "height": bh,
    }


def get_order_crop_region(window):
    """Dialogue box in absolute screen coordinates."""
    return _box(window, DLG_ANCHOR, DLG_POS, DLG_SIZE)


def get_prompt_region(window):
    return _box(window, PROMPT_ANCHOR, PROMPT_POS, PROMPT_SIZE)


def extract_order(text):
    """'Halo! Aku pesan [order] ya.' -> '[order]' (falls back to raw text); pattern depends on config.LANG."""
    m = re.search(ORDER_PATTERN, text, re.IGNORECASE)
    return m.group(1).strip() if m else text


def split_order(text):
    """(drink words, syrup words); the syrup words are None if the order does not mention one."""
    m = re.search(SYRUP_PATTERN, text, re.IGNORECASE)
    return (text[:m.start()], m.group(1)) if m else (text, None)


class Reading(NamedTuple):
    """What one look at the dialogue gave."""
    text: str
    menu: str | None
    syrup: str | None
    syrup_mentioned: bool   # the sentence says "rasa" / "with", even if the name after it is unreadable
    ended: bool             # the last word of the sentence was seen, so it is not still being typed

    @property
    def wants_syrup(self):
        return self.syrup_mentioned or self.menu in SYRUP_DRINKS

    @property
    def complete(self):
        return bool(self.menu and (self.syrup if self.wants_syrup else self.ended))


def read_customer_order(window, debug=False):
    """Read the dialogue box once.

    Windows OCR can garble a word at one size and read it at another, so an incomplete read is repeated
    with the other DLG_OCR_PASSES. Only what is still missing after that is guessed.
    """
    shot = vision.grab(get_order_crop_region(window))
    if debug:
        cv2.imwrite("debug_crop.png", vision.to_bgr(shot))

    first_text, drinks, syrups, menu, syrup, ended = "", [], [], None, None, False
    for scale, kept in DLG_OCR_PASSES:
        text = ocr.read_text(shot[:int(len(shot) * kept)], scale)
        if debug:
            print(f"  [order x{scale} {kept:.0%}] {text!r}")
        first_text = first_text or text
        ended = ended or re.search(ORDER_END, text, re.IGNORECASE) is not None
        order_text = extract_order(text)
        drink_words, syrup_words = split_order(order_text)
        drinks.append(drink_words)
        menu = menu or textmatch.best_match(drink_words, MENU)
        if syrup_words is None:
            syrup = syrup or textmatch.best_match(order_text, SYRUPS)
        else:
            syrups.append(syrup_words)
            syrup = syrup or textmatch.closest([syrup_words], SYRUPS, cutoff=0.7)
        reading = Reading(first_text, menu, syrup, bool(syrups), ended)
        if reading.complete:
            return reading

    return reading._replace(menu=menu or textmatch.closest(drinks, MENU),
                            syrup=syrup or textmatch.closest(syrups, SYRUPS))


def _prompt_strip_score(shot):
    """Similarity (0..1) of the prompt strip's text to PROMPT_TEXT."""
    score = 0.0
    for scale in PROMPT_OCR_SCALES:
        score = max(score, textmatch.ratio(ocr.read_text(shot, scale), PROMPT_TEXT))
        if score >= PROMPT_CUTOFF:
            break
    return score


# Frame-diff state for prompt_visible: skip OCR when the strip hasn't changed.
_prompt_gate = vision.FrameGate((32, 8), FRAME_DIFF_THRESHOLD)
_prompt_cached_result = False


def prompt_visible(window):
    global _prompt_cached_result
    shot = vision.grab(get_prompt_region(window))
    # If the strip is pixel-stable we can reuse the last OCR decision for free.
    if _prompt_gate.unchanged(shot):
        return _prompt_cached_result

    score = _prompt_strip_score(shot)
    if PROMPT_DEBUG:
        print(f"[prompt score] {score:.2f}")
    _prompt_cached_result = score >= PROMPT_CUTOFF
    return _prompt_cached_result


class _Poller:
    """Polls Roblox every POLL_MS and handles each customer dialogue.

    While the prompt is on screen: read the order (retrying a miss), then press DIALOGUE_KEY to close
    the dialogue, and press again only if the prompt is still there after CLOSE_GAP. The prompt
    staying visible is the verification, so nothing is pressed once the dialogue is gone.
    """

    def __init__(self, on_tick, enabled_event, on_status, schedule):
        self.on_tick = on_tick
        self.enabled_event = enabled_event
        self.on_status = on_status
        self.schedule = schedule
        self.was_visible = False
        self.last_shown = "-"
        self._reset_dialogue()

    def _reset_dialogue(self):
        self.read_tries = 0
        self.longest_text = 0
        self.order_found = False
        self.close_presses = 0
        self.next_action = 0.0

    def _status(self, text, tag=None):
        if self.on_status:
            self.on_status(text, tag)

    def _read_order(self, window):
        """Read the order once and publish it to ORDER. True if the dialogue can be closed.

        The line is typed out letter by letter, so reads that still find more text do not count as tries.
        An order that stays incomplete is left open for the player to read; "?" marks what is missing.
        """
        reading = read_customer_order(window, debug=DEBUG)
        menu, syrup = reading.menu, reading.syrup
        if len(reading.text) > self.longest_text:
            self.longest_text = len(reading.text)
        else:
            self.read_tries += 1

        ORDER.update(menu=menu, syrup=syrup)
        if menu or syrup:
            shown = " ".join(p for p in (menu or "?", syrup or ("?" if reading.wants_syrup else "")) if p)
        else:
            shown = reading.text
        self.last_shown = shown
        self._status(f"Order: {shown}")
        if DEBUG:
            print(shown)

        if reading.complete:
            return True
        # Fully typed, but either the end was unreadable or a drink that normally has a syrup came without one.
        plain_order = menu and not reading.syrup_mentioned and (reading.ended or menu not in SYRUP_DRINKS)
        return bool(plain_order and self.read_tries >= READ_TRIES)

    @staticmethod
    def _press_dialogue_key():
        try:
            keyboard.press(DIALOGUE_KEY)
            time.sleep(DIALOGUE_KEY_HOLD)
        except Exception:
            pass
        finally:
            try:
                keyboard.release(DIALOGUE_KEY)
            except Exception:
                pass

    def _drive_dialogue(self, window):
        """Called every poll while the prompt is visible."""
        if time.perf_counter() < self.next_action:
            return
        if not self.order_found:
            self.order_found = self._read_order(window)
            if not self.order_found:
                gap = READ_GAP if self.read_tries < READ_TRIES else REREAD_GAP
                self.next_action = time.perf_counter() + gap
                return
        elif self.close_presses >= CLOSE_TRIES:
            return
        self._press_dialogue_key()
        self.close_presses += 1
        self.next_action = time.perf_counter() + CLOSE_GAP

    def _poll_once(self):
        if self.enabled_event is not None and not self.enabled_event.is_set():
            self._status(f"Order: {self.last_shown}", STATUS_PAUSED)
            self.was_visible = False
            return
        window = get_roblox_client_rect()
        if window is None:
            self._status(f"Order: {self.last_shown}", STATUS_NOT_FOUND)
            self.was_visible = False
        elif winutil.foreground_window() != window["hwnd"]:
            self._status(f"Order: {self.last_shown}", STATUS_UNFOCUSED)
            self.was_visible = False
        else:
            self._status(f"Order: {self.last_shown}")
            visible = prompt_visible(window)
            if visible:
                if not self.was_visible:  # rising edge: a new dialogue
                    self._reset_dialogue()
                self._drive_dialogue(window)
            self.was_visible = visible
            if self.on_tick:
                self.on_tick(window)

    def poll(self):
        t0 = time.perf_counter()
        try:
            self._poll_once()
        except Exception as e:
            self._status(f"error: {e}", STATUS_ERROR)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if self.schedule:
            self.schedule(max(1, int(POLL_MS - elapsed_ms)), self.poll)


def main(on_tick=None, enabled_event=None, on_status=None, schedule=None):
    """Start polling. `on_status(text, tag)` gets one of the STATUS_* tags (None while running)."""
    poller = _Poller(on_tick, enabled_event, on_status, schedule)
    poller.poll()


if __name__ == "__main__":
    main()
