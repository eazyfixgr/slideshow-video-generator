"""Slideshow Video Creator Pro — entry point.

Εκτέλεση:  python "slideshow_app v4.py"

Η εφαρμογή ζει πλέον στο πακέτο ``slideshow/`` (ένα αρχείο ανά αρμοδιότητα).
Αυτό το αρχείο υπάρχει μόνο για να ξεκινάει την εφαρμογή, ώστε η εντολή που
χρησιμοποιούσες μέχρι τώρα να δουλεύει ακριβώς όπως πριν.

Η παλιά μονολιθική έκδοση φυλάσσεται στο
``old/slideshow_app v4 (single file, πριν το σπάσιμο).py``.
"""
import argparse
import ctypes
import json
import sys
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox

# Επιτρέπει το `import slideshow` ανεξάρτητα από τον φάκελο εκτέλεσης.
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from tkinterdnd2 import TkinterDnD
except ImportError:
    TkinterDnD = None


def _hide_own_console():
    """Hide a console created just for this Python process, never a real terminal."""
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return
    try:
        kernel = ctypes.windll.kernel32
        hwnd = kernel.GetConsoleWindow()
        if not hwnd:
            return
        processes = (ctypes.c_uint * 8)()
        count = kernel.GetConsoleProcessList(processes, 8)
        if count <= 1:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def _startup_error(root, title, error):
    try:
        from slideshow.error_ui import format_error_details, show_error
        details = format_error_details(title, type(error), error, error.__traceback__)
        show_error(root, title, details, wait=True)
    except Exception:
        try:
            messagebox.showerror("Startup error", f"{type(error).__name__}: {error}")
        except Exception:
            pass


def _install_error_hooks(app):
    def post(title, exc_type, exc_value, tb):
        try:
            app._post_ui(app._show_app_error, title, exc_type, exc_value, tb)
        except Exception:
            pass

    sys.excepthook = lambda exc_type, exc_value, tb: post(
        "Μη χειρισμένο σφάλμα εφαρμογής", exc_type, exc_value, tb)
    threading.excepthook = lambda args: post(
        "Σφάλμα σε εργασία παρασκηνίου", args.exc_type, args.exc_value, args.exc_traceback)


def main():
    _hide_own_console()
    parser = argparse.ArgumentParser(description="Slideshow Video Creator Pro")
    parser.add_argument("--update-ready", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--smoke-test-dir", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = TkinterDnD.Tk() if TkinterDnD is not None else tk.Tk()
    root.withdraw()

    splash = tk.Toplevel(root)
    splash.overrideredirect(True)
    splash.configure(bg="#101319")
    try:
        splash.attributes("-topmost", True)
    except tk.TclError:
        pass
    width, height = 500, 250
    x = max(0, (splash.winfo_screenwidth() - width) // 2)
    y = max(0, (splash.winfo_screenheight() - height) // 2)
    splash.geometry(f"{width}x{height}+{x}+{y}")

    card = tk.Frame(splash, bg="#101319", padx=34, pady=30)
    card.pack(fill="both", expand=True)
    tk.Label(card, text="SLIDESHOW", bg="#101319", fg="#e8bd79",
             font=("Segoe UI", 11, "bold")).pack(anchor="w")
    tk.Label(card, text="Video Creator Pro", bg="#101319", fg="#f1f3f7",
             font=("Segoe UI", 24, "bold")).pack(anchor="w", pady=(3, 4))
    status = tk.Label(card, text="Φόρτωση εφαρμογής…", bg="#101319", fg="#9da9b9",
                      font=("Segoe UI", 10))
    status.pack(anchor="w", pady=(0, 20))
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("Splash.Horizontal.TProgressbar", troughcolor="#12161d",
                    background="#e8bd79", bordercolor="#101319", lightcolor="#e8bd79",
                    darkcolor="#e8bd79")
    progress = ttk.Progressbar(card, mode="indeterminate", length=420,
                               style="Splash.Horizontal.TProgressbar")
    progress.pack(fill="x")
    progress.start(12)
    splash.update_idletasks()
    splash.update()
    splash_started = time.monotonic()

    loaded = queue.Queue()

    def import_application():
        try:
            from slideshow import deps as _deps
            from slideshow import app as app_module
            if args.smoke_test_dir:
                # Used to verify portable builds without touching a real profile.
                app_module.APP_DIR = args.smoke_test_dir.resolve()
            loaded.put((app_module.SlideshowApp, None))
        except BaseException as exc:
            loaded.put((None, exc))

    threading.Thread(target=import_application, daemon=True).start()

    def check_loaded():
        try:
            app_class, error = loaded.get_nowait()
        except queue.Empty:
            root.after(30, check_loaded)
            return
        if error is not None:
            progress.stop()
            splash.destroy()
            root.deiconify()
            _startup_error(root, "Αποτυχία φόρτωσης", error)
            root.destroy()
            return

        try:
            status.config(text="Φορτώνω το περιβάλλον εργασίας…")
            app = app_class(root, show_welcome=False)
            _install_error_hooks(app)
        except Exception as exc:
            progress.stop()
            splash.destroy()
            root.deiconify()
            _startup_error(root, "Αποτυχία εκκίνησης", exc)
            root.destroy()
            return

        remaining = max(0, int((2.0 - (time.monotonic() - splash_started)) * 1000) + 1)

        def finish_startup():
            progress.stop()
            splash.destroy()
            app._root_hidden_until_welcome = True
            app.show_welcome_screen()
            if args.update_ready:
                from slideshow.version import installed_version
                args.update_ready.write_text(json.dumps({"version": installed_version()}),
                                             encoding="utf-8")
            if args.smoke_test_dir:
                root.after(1500, root.destroy)

        root.after(remaining, finish_startup)

    root.after(25, check_loaded)
    root.mainloop()


if __name__ == "__main__":
    main()
