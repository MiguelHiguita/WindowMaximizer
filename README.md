# WindowMaximizer

A small Windows background monitor that makes newly opened application windows appear maximized and in front, built only with the Win32 API through `ctypes`.

> This is a sanitized portfolio version of an internal automation I built at work. Company names, endpoints, credentials and data were replaced with placeholders, so it will not run against the original systems as-is.

## What it does

- Maximizes every new top-level window that can be maximized and brings it to the foreground.
- Also handles windows of processes started shortly before the monitor itself started.
- Ignores the taskbar, desktop, tool windows, child windows and anything listed in `EXCLUDED_PROCESSES` / `EXCLUDED_CLASSES`.
- Keeps a rotating log in `logs/`.

## How it works

- **Event hooks**: `SetWinEventHook` listens to `EVENT_OBJECT_SHOW` and `EVENT_OBJECT_UNCLOAKED`, so there is no polling over the window list.
- **Settling delay**: each new window waits a short time before being processed, because many applications resize themselves right after showing up.
- **Foreground handling**: `SetForegroundWindow` with fallbacks (`AttachThreadInput` and a simulated Alt key press).
- **Single instance and stop signal**: a named mutex avoids duplicates and a named event allows `--stop` to end the running instance cleanly.
- **Watchdog**: `maximize_windows.ps1` generates a VBScript watchdog and registers a scheduled task (at logon and every 5 minutes) that starts the monitor only when it is not running.

## Tech stack

Python 3 (standard library, `ctypes`), PowerShell, VBScript, Windows Task Scheduler.

## Project structure

```
WindowMaximizer/
  maximize_windows.pyw
  maximize_windows.ps1
  vigilante_maximize_windows.vbs
  requirements.txt
```

## Setup

No third-party packages are needed. `pythonw.exe` must be available in the PATH. Install the watchdog task from a regular PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\maximize_windows.ps1
```

The script uses the folder where it is located, stops any running instance, regenerates the VBScript watchdog and registers the task "Vigilante Maximizar Ventanas".

## Usage

- Start manually: `pythonw maximize_windows.pyw`
- Stop the running instance: `pythonw maximize_windows.pyw --stop`
- Logs: `logs/maximize_windows.log`

Author: Miguel Angel Gonzalez Higuita
