# ClickFlow – Python Auto Clicker & Macro Recorder

ClickFlow is a full-featured auto clicker and macro recorder built with Python and Tkinter. It automates mouse clicks, records keyboard and mouse actions, and replays them with flexible timing controls.

> Milestone: this is my first coding project, built in roughly four hours.

## Preview

<img width="501" height="344" alt="image" src="https://github.com/user-attachments/assets/75a306be-9a13-48d3-94d5-089fcbba97d5" />


## Features

- Auto clicker with custom intervals in hours, minutes, seconds, and milliseconds, plus optional random jitter.
- Choose mouse button (Left, Right, Middle) and click type (Single or Double).
- Repeat a set number of times or run until stopped; optional interval between loops.
- Macro recorder captures mouse moves, clicks, and key presses with optional filtering for moves or delays.
- Adjustable playback speed; start/stop playback or recording with global hotkeys (defaults: Ctrl+1 and Ctrl+3).
- Pick a fixed cursor location or use the current cursor; toggle always-on-top.
- Optional minimize-on-record/playback and system notifications.
- Post-playback actions: idle, quit, lock, log off, shut down, standby, or hibernate.

## Download

- Windows executable: [dist/ClickFlow.exe](dist/ClickFlow.exe)

## Run from source

1) Clone the repo
```bash
git clone https://github.com/CXLC-DEV/ClickFlow.git
cd ClickFlow
```
2) (Optional) Create a virtual environment
```bash
python -m venv .venv
.\.venv\Scripts\activate
```
3) Install dependencies
```bash
pip install -r requirements.txt
```
4) Run the app
```bash
python main.py
```
If you need to interact with protected apps (like some full-screen games), run the program as Administrator.

## Build your own executable

From the repo root (with the virtual environment active):
```bash
pyinstaller --noconfirm --onefile --noconsole \
  --add-data "images;images" \
  --hidden-import pynput.keyboard --hidden-import pynput.mouse \
  main.py
```
The executable will be generated at `dist/ClickFlow.exe`.

## Requirements

- Python 3.10+ (Tkinter included with standard installs)
- pynput
- Pillow
- winotify

## About the developer

- GitHub: https://github.com/CXLC-DEV

## Disclaimer

This software is for educational and testing purposes only. Use at your own risk in online games or other protected environments.
