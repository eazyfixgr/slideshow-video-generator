"""Rendering and showing the photo/video preview frames."""

import io
import json
import os
import random
import re
import subprocess
import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext, simpledialog

from .deps import (Image, ImageTk, ImageFilter, ImageDraw, ImageFont, ImageEnhance,
                   VideoFileClip, AudioFileClip, concatenate_audioclips, np,
                   DND_FILES, TkinterDnD, TKDND_AVAILABLE)
from .slide_design import render_design_layers


PREVIEW_PROFILES = {
    "auto": ("Αυτόματο (30 fps)", None, 30),
    "720p": ("Ομαλό 720p (30 fps)", 1280, 30),
    "540p": ("Γρήγορο 540p (24 fps)", 960, 24),
    "360p": ("Μέγιστη ταχύτητα 360p (20 fps)", 640, 20),
    "full": ("Πλήρης ανάλυση (30 fps)", 0, 30),
}


class PreviewMixin:
    """Rendering and showing the photo/video preview frames."""

    def _preview_render_size(self):
        try:
            width, height = map(int, self.settings.get("resolution", "1080x1080").split("x"))
        except (TypeError, ValueError):
            width, height = 1080, 1080
        profile = self.settings.get("preview_profile", "auto")
        _label, longest, fps = PREVIEW_PROFILES.get(profile, PREVIEW_PROFILES["auto"])
        if longest == 0:
            return width, height, fps
        if longest is None:
            canvas = getattr(self, "preview_canvas", None)
            try:
                cw, ch = canvas.winfo_width(), canvas.winfo_height()
            except (AttributeError, tk.TclError):
                cw = ch = 0
            auto_limit = 540 / max(width, height)
            if cw > 32 and ch > 32:
                scale = min(cw / width, ch / height, auto_limit, 1.0)
            else:
                scale = min(auto_limit, 1.0)
            return (max(2, round(width * scale)), max(2, round(height * scale)), fps)
        scale = min(1.0, float(longest) / max(width, height))
        return (max(2, round(width * scale)), max(2, round(height * scale)), fps)

    def _save_preview_profile(self, _event=None):
        label = self.preview_profile_var.get()
        key = next((name for name, values in PREVIEW_PROFILES.items()
                    if values[0] == label), "auto")
        if self.settings.get("preview_profile") != key:
            self.settings["preview_profile"] = key
            self.save_settings()
            self._schedule_preview(100)

    def generate_preview(self):
        if not self.media_files:
            messagebox.showinfo("Preview", "Πρόσθεσε πρώτα φωτογραφίες ή βίντεο στο project.")
            return
        threading.Thread(target=self._preview_task,
                         args=(self._preview_render_size(),), daemon=True).start()


    def _schedule_preview(self, delay=700):
        """Refresh the preview automatically (debounced) after any change."""
        if self._preview_job:
            try:
                self.root.after_cancel(self._preview_job)
            except Exception:
                pass
        self._preview_job = self.root.after(delay, self._auto_preview)


    def _auto_preview(self):
        self._preview_job = None
        if getattr(self, "_preview_playing", False):
            return
        if self.media_files:
            self.generate_preview()


    def _preview_task(self, render_size=None):
        try:
            if not getattr(self, "media_files", None):
                self._post_ui(self._clear_preview, self.preview_canvas)
                return
            w, h, _fps = render_size or self._preview_render_size()
            selected = sorted(getattr(self, "selected_indices", set()))
            index = selected[0] if selected else 0
            if not (0 <= index < len(self.media_files)):
                index = 0
            m_type, path, edit = self.media_files[index]
            if m_type == "video":
                t_start = float(edit.get("trim_start") or 0.0)
                self._render_preview(path, "video", w, h, self.preview_canvas,
                                     edit, t_start)
            else:
                self._render_preview(path, "image", w, h, self.preview_canvas, edit)
        except Exception as error:
            self._post_ui(self._show_app_error, "Σφάλμα προεπισκόπησης",
                          type(error), error, error.__traceback__)


    @staticmethod
    def _wm_xy(position, width, height, w, h, margin=10):
        return {
            "top_left": (margin, margin),
            "top_right": (width - w - margin, margin),
            "bottom_left": (margin, height - h - margin),
            "bottom_right": (width - w - margin, height - h - margin),
            "center": ((width - w) // 2, (height - h) // 2),
        }.get(position, (width - w - margin, height - h - margin))

    def _apply_watermark_overlay(self, frame):
        """Composite the logo and/or text watermark like the export does."""
        img_wm = self._effective_image_watermark()
        txt_wm = self._effective_text_watermark()
        width, height = frame.size
        base = frame.convert("RGBA")

        if img_wm and Path(img_wm["path"]).exists():
            try:
                logo = Image.open(img_wm["path"]).convert("RGBA")
            except Exception:
                logo = None
            if logo is not None:
                wm_w = max(1, int(width * img_wm["size_pct"] / 100))
                wm_h = max(1, round(logo.height * wm_w / logo.width))
                logo = logo.resize((wm_w, wm_h), Image.Resampling.LANCZOS)
                alpha = max(0.0, min(1.0, float(img_wm["opacity"]) / 100.0))
                if alpha < 1.0:
                    logo.putalpha(logo.getchannel("A").point(lambda v: int(v * alpha)))
                base.alpha_composite(
                    logo, self._wm_xy(img_wm["position"], width, height, wm_w, wm_h))

        if txt_wm:
            font_size = max(8, int(height * txt_wm["size_pct"] / 100))
            timg = self._watermark_text_image(txt_wm["text"], txt_wm["color"], font_size,
                                              txt_wm["opacity"] / 100.0)
            base.alpha_composite(
                timg, self._wm_xy(txt_wm["position"], width, height, timg.width, timg.height))

        return base.convert(frame.mode)

    def _clear_preview(self, canvas):
        canvas.delete("all")
        if hasattr(canvas, 'full_image'):
            del canvas.full_image


    def _render_design_fitmove_preview(self, img, edit, m_type, w, h, presentation, progress=0.0):
        """First frame for design templates, matching the export layout."""
        layout = presentation.get("text_layout")
        if m_type == "video":
            below_media = (layout == "below" or
                           bool(self.settings.get("auto_position_videos", False)))
            if below_media:
                return self._render_design_frame(img, edit, m_type, w, h)[0]
        if self._slide_background_mode(presentation) != "fit_and_move":
            return self._render_design_frame(img, edit, m_type, w, h)[0]
        fields = self._presentation_fields(presentation, m_type)
        before = self._presentation_before_image(presentation, fallback=img)
        base, overlay, rect, _overflow = render_design_layers(
            w, h, presentation, fields, before_image=before,
            video_source=img if m_type == "video" else None)
        x, y, rw, rh = rect
        region = self._fit_image_logic(img, rw, rh, m_type, text="",
                                       presentation=presentation)
        fit_move_data = getattr(region, "fit_move_data", None)
        if fit_move_data is None:
            return self._render_design_frame(img, edit, m_type, w, h)[0]
        moving = self._render_fit_and_move_frame(
            Image.new("RGB", (max(1, rw), max(1, rh))), fit_move_data,
            progress, max(1, rw), max(1, rh))
        frame = base.copy()
        frame.paste(moving, (x, y))
        return Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")

    def _preview_frame_image(self, path, m_type, w, h, edit=None, t_start=0.0, progress=0.0):
        """Render the first frame of the export for this media type (full
        resolution), then downscale only for display. For fit_and_move the
        export picks a random pan direction, so this shows the pan start -
        the text layout is identical for every pan position."""
        edit = edit or {}
        presentation = self._presentation_for(edit)
        if presentation["template"] == "legacy":
            try:
                project_w = int(self.settings.get("resolution", "1080x1080").split("x")[0])
            except (TypeError, ValueError):
                project_w = w
            if project_w > w and presentation.get("font_size"):
                presentation = {**presentation, "font_size": max(
                    6, round(float(presentation["font_size"]) * w / project_w))}
        text = self._presentation_text(presentation, m_type)
        source_limit = max(w, h)

        def fit_source(image):
            if max(image.size) > source_limit:
                image.thumbnail((source_limit, source_limit), Image.Resampling.LANCZOS)
            return image

        if m_type == "image":
            img = fit_source(Image.open(path))
            img = self._apply_image_edit(img, edit, path, m_type="image")
            if presentation["template"] != "legacy":
                frame = self._render_design_fitmove_preview(
                    img, edit, "image", w, h, presentation, progress)
            else:
                frame = self._fit_image_logic(img, w, h, "image", text=text,
                                              presentation=presentation)
                fit_move_data = getattr(frame, 'fit_move_data', None)
                if fit_move_data is not None:
                    # Actual first frame of the pan animation (t=0), not the middle.
                    overlay = self._make_text_overlay(text, w, h,
                                                      align=presentation["text_align"],
                                                      presentation=presentation)
                    frame = self._render_fit_and_move_frame(frame, fit_move_data, progress, w, h, overlay)
                else:
                    frame = self.render_text_on_image(frame, text, w, h,
                                                      align=presentation["text_align"],
                                                      presentation=presentation)
        else:
            if t_start > 0.005:
                raw = self._video_frame_at(path, t_start)
            else:
                raw = self._video_first_frame(path)
            first = self._apply_image_edit(fit_source(raw), edit, m_type="video")
            if presentation["template"] != "legacy":
                frame = self._render_design_fitmove_preview(
                    first, edit, "video", w, h, presentation)
            else:
                layout = presentation.get("text_layout")
                below = (layout == "below" or
                         bool(self.settings.get("auto_position_videos", False)))
                if below:
                    frame = self._render_auto_position_video(first, presentation, text, w, h)
                else:
                    frame = self._render_video_first_frame(first, w, h)
                    frame = self.render_text_on_image(frame, text, w, h,
                                                      align=presentation["text_align"],
                                                      presentation=presentation)

        frame = self._apply_watermark_overlay(frame)
        return frame

    def _render_preview(self, path, m_type, w, h, canvas, edit=None, t_start=0.0,
                        display_token=None):
        frame = self._preview_frame_image(path, m_type, w, h, edit, t_start)
        full = frame.copy()
        # Pass the PIL image through after(); PhotoImage must be built in the
        # main thread, not in this worker thread. The display size is chosen
        # later from the canvas' real size, so it follows window resizing.
        if display_token is None:
            self._post_ui(self._show_preview, canvas, full)
        else:
            self._post_ui(self._show_live_render_preview, display_token, canvas, full)


    def _show_preview(self, canvas, full):
        canvas.full_image = full   # kept for the click-to-zoom view
        self._draw_preview_display(canvas)


    def _on_preview_configure(self, canvas):
        """Re-fit the displayed frame when the canvas changes size (debounced)."""
        job = getattr(canvas, "_resize_job", None)
        if job:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        canvas._resize_job = self.root.after(80, lambda: self._draw_preview_display(canvas))


    def _draw_preview_display(self, canvas):
        """Scale the stored full-resolution frame to the canvas' current size."""
        full = getattr(canvas, 'full_image', None)
        if full is None:
            return
        try:
            cw, ch = canvas.winfo_width(), canvas.winfo_height()
            if cw <= 2 or ch <= 2:
                cw, ch = self._preview_canvas_size(full.width, full.height)
            ar = full.width / full.height
            if cw / ch > ar:
                dh = ch
                dw = max(1, int(round(ch * ar)))
            else:
                dw = cw
                dh = max(1, int(round(cw / ar)))
            disp = full.resize((dw, dh), Image.Resampling.LANCZOS)
            tk_p = ImageTk.PhotoImage(disp)
            canvas.delete("all")
            x0 = (cw - dw) // 2
            y0 = (ch - dh) // 2
            canvas.create_image(x0, y0, image=tk_p, anchor="nw")
            canvas.img = tk_p   # keep a reference so it isn't garbage-collected
            guides = getattr(self, "safe_guides_var", None)
            if guides is not None and guides.get():
                from .ui_widgets import draw_safe_guides
                draw_safe_guides(canvas, (x0, y0, x0 + dw, y0 + dh))
        except tk.TclError:
            pass


    def _show_preview_zoom(self, canvas):
        """Open the full-resolution first frame in a scrollable window."""
        full = getattr(canvas, 'full_image', None)
        if full is None:
            return
        top = tk.Toplevel(self.root)
        top.title("Προεπισκόπηση - πραγματικό μέγεθος")
        top.transient(self.root)
        c = tk.Canvas(top, bg='black', highlightthickness=0)
        sb_y = ttk.Scrollbar(top, orient='vertical', command=c.yview)
        sb_x = ttk.Scrollbar(top, orient='horizontal', command=c.xview)
        c.configure(xscrollcommand=sb_x.set, yscrollcommand=sb_y.set)
        c.grid(row=0, column=0, sticky='nsew')
        sb_y.grid(row=0, column=1, sticky='ns')
        sb_x.grid(row=1, column=0, sticky='ew')
        top.rowconfigure(0, weight=1)
        top.columnconfigure(0, weight=1)
        tk_p = ImageTk.PhotoImage(full)
        c.create_image(0, 0, image=tk_p, anchor='nw')
        c.config(scrollregion=c.bbox('all'), width=min(full.width, 900), height=min(full.height, 700))
        c.img = tk_p  # keep a reference

