import ctypes
import logging
import os
import sys
import time
from ctypes import wintypes
from logging.handlers import RotatingFileHandler

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(SCRIPT_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "maximize_windows.log")

MUTEX_NAME = "Local\\MaximizeWindowsMutex"
STOP_EVENT_NAME = "Local\\MaximizeWindowsStopEvent"
SETTLE_DELAY_SECONDS = 0.3
RESTART_DELAY_MS = 5000
LOOP_TIMEOUT_MS = 100
PRUNE_INTERVAL_SECONDS = 60
RECENT_PROCESS_SECONDS = 600
FILETIME_TICKS_PER_SECOND = 10_000_000
EXCLUDED_PROCESSES = set()
EXCLUDED_CLASSES = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Progman",
    "WorkerW",
    "Windows.UI.Core.CoreWindow",
}

EVENT_OBJECT_SHOW = 0x8002
EVENT_OBJECT_UNCLOAKED = 0x8018
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
OBJID_WINDOW = 0
CHILDID_SELF = 0
GA_ROOT = 2
GW_OWNER = 4
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CHILD = 0x40000000
WS_MAXIMIZEBOX = 0x00010000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SW_MAXIMIZE = 3
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
EVENT_MODIFY_STATE = 0x0002
ERROR_ALREADY_EXISTS = 183
QS_ALLINPUT = 0x04FF
PM_REMOVE = 0x0001
WAIT_OBJECT_0 = 0x00000000
WAIT_FAILED = 0xFFFFFFFF
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

LONG_PTR = ctypes.c_ssize_t
WinEventProc = ctypes.WINFUNCTYPE(
    None,
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.HWND,
    wintypes.LONG,
    wintypes.LONG,
    wintypes.DWORD,
    wintypes.DWORD,
)
WndEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.SetWinEventHook.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HMODULE,
    WinEventProc,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
]
user32.SetWinEventHook.restype = wintypes.HANDLE
user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
user32.UnhookWinEvent.restype = wintypes.BOOL
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.IsZoomed.restype = wintypes.BOOL
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindowAsync.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.InternalGetWindowText.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.InternalGetWindowText.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.keybd_event.restype = None
user32.MsgWaitForMultipleObjects.argtypes = [
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.BOOL,
    wintypes.DWORD,
    wintypes.DWORD,
]
user32.MsgWaitForMultipleObjects.restype = wintypes.DWORD
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = LONG_PTR
user32.EnumWindows.argtypes = [WndEnumProc, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

window_long_func = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
window_long_func.argtypes = [wintypes.HWND, ctypes.c_int]
window_long_func.restype = LONG_PTR

kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.SetEvent.restype = wintypes.BOOL
kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
kernel32.ResetEvent.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetProcessTimes.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
]
kernel32.GetProcessTimes.restype = wintypes.BOOL
kernel32.GetSystemTimeAsFileTime.argtypes = [ctypes.POINTER(wintypes.FILETIME)]
kernel32.GetSystemTimeAsFileTime.restype = None

dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

logger = logging.getLogger("maximize_windows")
pending_windows = {}
processed_windows = set()


def setup_logger():
    if logger.handlers:
        return
    os.makedirs(LOG_DIR, exist_ok=True)
    handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)


def get_class_name(hwnd):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, len(buffer))
    return buffer.value


def get_window_title(hwnd):
    buffer = ctypes.create_unicode_buffer(512)
    user32.InternalGetWindowText(hwnd, buffer, len(buffer))
    return buffer.value


def get_process_name(hwnd):
    process_id = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
    process_handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process_id.value)
    if not process_handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(process_handle, 0, buffer, ctypes.byref(size)):
            return os.path.basename(buffer.value)
        return ""
    finally:
        kernel32.CloseHandle(process_handle)


def filetime_to_int(filetime):
    return (filetime.dwHighDateTime << 32) | filetime.dwLowDateTime


def get_process_age_seconds(hwnd):
    process_id = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
    process_handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process_id.value)
    if not process_handle:
        return None
    try:
        creation_time = wintypes.FILETIME()
        exit_time = wintypes.FILETIME()
        kernel_time = wintypes.FILETIME()
        user_time = wintypes.FILETIME()
        if not kernel32.GetProcessTimes(
            process_handle,
            ctypes.byref(creation_time),
            ctypes.byref(exit_time),
            ctypes.byref(kernel_time),
            ctypes.byref(user_time),
        ):
            return None
        current_time = wintypes.FILETIME()
        kernel32.GetSystemTimeAsFileTime(ctypes.byref(current_time))
        return (filetime_to_int(current_time) - filetime_to_int(creation_time)) / FILETIME_TICKS_PER_SECOND
    finally:
        kernel32.CloseHandle(process_handle)


def is_cloaked(hwnd):
    cloaked = wintypes.DWORD()
    result = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return result == 0 and cloaked.value != 0


def is_eligible(hwnd):
    style = window_long_func(hwnd, GWL_STYLE)
    ex_style = window_long_func(hwnd, GWL_EXSTYLE)
    if style & WS_CHILD or not style & WS_MAXIMIZEBOX:
        return False
    if ex_style & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE):
        return False
    if get_class_name(hwnd) in EXCLUDED_CLASSES:
        return False
    owner = user32.GetWindow(hwnd, GW_OWNER)
    if owner and user32.IsWindowVisible(owner):
        return False
    return True


def bring_to_front(hwnd):
    if user32.GetForegroundWindow() == hwnd:
        return
    if user32.SetForegroundWindow(hwnd) and user32.GetForegroundWindow() == hwnd:
        return
    current_thread = kernel32.GetCurrentThreadId()
    foreground_thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = False
    if foreground_thread and foreground_thread != current_thread:
        attached = bool(user32.AttachThreadInput(current_thread, foreground_thread, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(current_thread, foreground_thread, False)
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.SetForegroundWindow(hwnd)


def handle_window(hwnd):
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or is_cloaked(hwnd):
        return
    processed_windows.add(hwnd)
    if not is_eligible(hwnd):
        return
    process_name = get_process_name(hwnd)
    if process_name.lower() in EXCLUDED_PROCESSES:
        return
    if not user32.IsZoomed(hwnd):
        user32.ShowWindowAsync(hwnd, SW_MAXIMIZE)
    bring_to_front(hwnd)
    logger.info("Ventana maximizada: %s | %s", process_name, get_window_title(hwnd))


def on_win_event(hook, event, hwnd, id_object, id_child, event_thread, event_time):
    try:
        if id_object != OBJID_WINDOW or id_child != CHILDID_SELF or not hwnd:
            return
        if hwnd in processed_windows or hwnd in pending_windows:
            return
        if user32.GetAncestor(hwnd, GA_ROOT) != hwnd:
            return
        pending_windows[hwnd] = time.monotonic() + SETTLE_DELAY_SECONDS
    except Exception:
        logger.exception("Error en el evento de la ventana %s", hwnd)


def queue_recent_windows():
    found_windows = []

    def collect_window(hwnd, lparam):
        found_windows.append(hwnd)
        return True

    user32.EnumWindows(WndEnumProc(collect_window), 0)
    due_time = time.monotonic() + SETTLE_DELAY_SECONDS
    queued_count = 0
    for hwnd in found_windows:
        if not hwnd or hwnd in processed_windows or hwnd in pending_windows:
            continue
        if not user32.IsWindowVisible(hwnd):
            continue
        process_age = get_process_age_seconds(hwnd)
        if process_age is not None and process_age <= RECENT_PROCESS_SECONDS:
            pending_windows[hwnd] = due_time
            queued_count += 1
    logger.info("Ventanas abiertas antes del inicio en cola: %s", queued_count)


def process_pending_windows():
    now = time.monotonic()
    ready_windows = [hwnd for hwnd, due_time in pending_windows.items() if due_time <= now]
    for hwnd in ready_windows:
        pending_windows.pop(hwnd, None)
        try:
            handle_window(hwnd)
        except Exception:
            logger.exception("Error procesando la ventana %s", hwnd)


def prune_processed_windows():
    closed_windows = [hwnd for hwnd in processed_windows if not user32.IsWindow(hwnd)]
    for hwnd in closed_windows:
        processed_windows.discard(hwnd)


def run_message_loop(stop_event):
    handles = (wintypes.HANDLE * 1)(stop_event)
    message = wintypes.MSG()
    last_prune = time.monotonic()
    while True:
        result = user32.MsgWaitForMultipleObjects(1, handles, False, LOOP_TIMEOUT_MS, QS_ALLINPUT)
        if result == WAIT_OBJECT_0:
            return
        if result == WAIT_FAILED:
            raise ctypes.WinError(ctypes.get_last_error())
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, PM_REMOVE):
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        process_pending_windows()
        if time.monotonic() - last_prune >= PRUNE_INTERVAL_SECONDS:
            prune_processed_windows()
            last_prune = time.monotonic()


def run_monitor(stop_event):
    callback = WinEventProc(on_win_event)
    hooks = [
        user32.SetWinEventHook(
            event,
            event,
            None,
            callback,
            0,
            0,
            WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS,
        )
        for event in (EVENT_OBJECT_SHOW, EVENT_OBJECT_UNCLOAKED)
    ]
    try:
        if not all(hooks):
            raise ctypes.WinError(ctypes.get_last_error())
        logger.info("Monitor de ventanas iniciado")
        try:
            queue_recent_windows()
        except Exception:
            logger.exception("Error revisando las ventanas abiertas antes del inicio")
        run_message_loop(stop_event)
        logger.info("Monitor de ventanas detenido")
    finally:
        for hook in hooks:
            if hook:
                user32.UnhookWinEvent(hook)


def acquire_single_instance():
    ctypes.set_last_error(0)
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(mutex)
        return None
    return mutex


def stop_running_instance():
    stop_event = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, STOP_EVENT_NAME)
    if not stop_event:
        logger.info("No hay una instancia en ejecución para detener")
        return
    try:
        kernel32.SetEvent(stop_event)
        logger.info("Señal de detención enviada")
    finally:
        kernel32.CloseHandle(stop_event)


def main():
    setup_logger()
    if "--stop" in sys.argv[1:]:
        stop_running_instance()
        return
    mutex = acquire_single_instance()
    if not mutex:
        logger.info("Ya hay una instancia en ejecución")
        return
    stop_event = None
    try:
        stop_event = kernel32.CreateEventW(None, True, False, STOP_EVENT_NAME)
        if not stop_event:
            raise ctypes.WinError(ctypes.get_last_error())
        kernel32.ResetEvent(stop_event)
        while True:
            try:
                run_monitor(stop_event)
                break
            except Exception:
                logger.exception("Fallo en el monitor de ventanas; se reinicia en %s ms", RESTART_DELAY_MS)
                pending_windows.clear()
                if kernel32.WaitForSingleObject(stop_event, RESTART_DELAY_MS) == WAIT_OBJECT_0:
                    break
    except Exception:
        logger.exception("Error fatal en el monitor de ventanas")
    finally:
        if stop_event:
            kernel32.CloseHandle(stop_event)
        kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
