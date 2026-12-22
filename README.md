# cdidbarista
stupid fuck machine learnig projet

clearly wip, for when cdid releases the brand new barista job rework

features: auto read order, auto select cup/syrup, auto coffee minigame

## Installation
1. Install Python 3.14 (3.11, 3.12 and 3.13 also work)
    1. Open Windows Store, install 'Python Install Manager'
    2. Open Command Prompt, type `py install 3.14`
2. Click the green "<> Code" button above, then Download ZIP
3. Unzip the project folder
4. Open config.py on Notepad, set `LANG = "id"` or `LANG = "en"` depending on your in-game language.

`run.bat` sets `UI_SCALE` from your Windows display scale on every launch. If you just changed the scale, sign out of Windows and back in first.

Text is read with the OCR built into Windows, using its English pack (also for `LANG = "id"`). If the bot says the pack is missing, open PowerShell as administrator, run this, then start the bot again:

```text
Add-WindowsCapability -Online -Name "Language.OCR~~~en-US~0.0.1.0"
```

Updating from a version that used EasyOCR? Delete the `.venv` folder once to free the space it used; `run.bat` recreates it.

## Usage
Double-click `run.bat`, Do NOT double-click `main.py`.

F6 to toggle on/off, F7 to terminate. Keybinds changeable in config.py

For manual setup, set `UI_SCALE` in config.py to your Windows display scale (Settings > System > Display, 100% = 1.0, 150% = 1.5), then open a terminal in the project folder and run:

```text
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

currently windows only

## Layout

* `main.py` overlay and process setup, `order.py` order/dialogue OCR, `cup.py` / `syrup.py` picker clicks (both built on `choice.py`), `coffee.py` brew minigame bot.
* Shared helpers: `ocr.py` (Windows OCR), `vision.py` (screen capture + frame-change gate), `textmatch.py` (fuzzy OCR matching), `winutil.py` (game window + mouse input).