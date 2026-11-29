"""Readable, copyable crash reports for Python and frozen Windows builds."""

import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import ttk
from tkinter import scrolledtext


def format_error_details(title, exc_type, exc_value, tb, extra=None):
    try:
        from .version import installed_version
        version = installed_version()
    except Exception:
        version = "unknown"
    lines = [
        "Slideshow Video Creator Pro - error report",
        f"Time: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"Version: {version}",
        f"Frozen EXE: {bool(getattr(sys, 'frozen', False))}",
        f"Python: {sys.version}",
        f"Platform: {platform.platform()}",
        f"Working directory: {Path.cwd()}",
        f"Executable: {sys.executable}",
        "",
        f"Error: {title}",
        f"Type: {getattr(exc_type, '__name__', str(exc_type))}",
        f"Message: {exc_value}",
        "",
        "Traceback:",
        "".join(traceback.format_exception(exc_type, exc_value, tb)).rstrip(),
    ]
    if extra:
        lines += ["", str(extra).rstrip()]
    return "\n".join(lines)


def _copy_to_clipboard(root, text, status):
    try:
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update_idletasks()
        status.set("Αντιγράφηκαν τα στοιχεία σφάλματος.")
    except tk.TclError:
        status.set("Δεν ήταν δυνατή η αντιγραφή.")


def show_error(root, title, details, wait=False):
    """Show a modal report with the full traceback and a copy button."""
    try:
        if root is None or not root.winfo_exists():
            raise tk.TclError()
        if root.state() == "withdrawn":
            root.deiconify()
        dialog = tk.Toplevel(root)
        dialog.title("Σφάλμα εφαρμογής")
        dialog.geometry("780x600")
        dialog.minsize(520, 360)
        dialog.transient(root)
        dialog.grab_set()
        body = ttk.Frame(dialog, padding=14)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=title, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(body, text="Η εφαρμογή εμφάνισε σφάλμα. Τα παρακάτω στοιχεία βοηθούν "
                             "να βρεθεί και να διορθωθεί το πρόβλημα.",
                  wraplength=720, foreground="#5b6575").pack(anchor="w", pady=(4, 8))
        text = scrolledtext.ScrolledText(body, wrap="word", height=22,
                                         font=("Consolas", 9))
        text.pack(fill="both", expand=True)
        text.insert("1.0", details)
        text.configure(state="disabled")
        status = tk.StringVar()
        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Αντιγραφή σφαλμάτων",
                   command=lambda: _copy_to_clipboard(root, details, status)).pack(side="left")
        ttk.Button(buttons, text="Κλείσιμο",
                   command=dialog.destroy).pack(side="right")
        ttk.Label(body, textvariable=status, foreground="#2d6cdf").pack(anchor="w", pady=(5, 0))
        dialog.lift()
        dialog.focus_force()
        if wait:
            root.wait_window(dialog)
        return dialog
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None, str(details)[-3500:], str(title), 0x10)
        except Exception:
            pass
