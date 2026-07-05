"""
Lane Magnifier
--------------
A tool that grabs two chosen rectangles of your screen (e.g. the two note
lanes in a rhythm game), rotates each one, and shows them side-by-side in a
small floating window that stays on top of the game - always vertical, no
matter how the original lanes are angled on screen.

You never need to edit this file. All the numbers you might want to change
live in the Settings window that pops up, and are saved automatically to
"magnifier_config.json" next to this script.

Requirements (install once):
    pip install mss pillow
"""

import json
import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import mss
    from PIL import Image, ImageTk
except ImportError:
    print("Missing packages. Please run:  pip install mss pillow")
    sys.exit(1)


CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "magnifier_config.json")

DEFAULT_CONFIG = {
    "region_a": {"x": 100, "y": 250, "w": 250, "h": 300, "angle": 0},
    "region_b": {"x": 500, "y": 250, "w": 250, "h": 300, "angle": 0},
    "output_width": 220,   # width (in pixels) of EACH rotated lane in the preview window
    "gap": 12,             # gap in pixels between the two lanes in the preview
    "fps": 30,             # how many times per second the preview refreshes
    "preview_x": 900,      # where the floating preview window opens
    "preview_y": 60,
}


def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                data = json.load(f)
            # fill in any missing keys with defaults (keeps old config files working)
            merged = json.loads(json.dumps(DEFAULT_CONFIG))
            for k, v in data.items():
                if isinstance(v, dict) and k in merged:
                    merged[k].update(v)
                else:
                    merged[k] = v
            return merged
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w") as f:
            json.dump(cfg, f, indent=2)
    except Exception as e:
        print("Could not save config:", e)


class CalibrationOverlay:
    """A see-through colored rectangle drawn on top of the real screen,
    used only to help you line the numbers up with the game's lanes."""

    def __init__(self, root, color):
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)          # no title bar / borders
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.35)       # see-through
        self.win.configure(bg=color)
        self.win.withdraw()

    def show_at(self, x, y, w, h):
        self.win.geometry(f"{max(1,int(w))}x{max(1,int(h))}+{int(x)}+{int(y)}")
        self.win.deiconify()
        self.win.lift()

    def hide(self):
        self.win.withdraw()


class MagnifierApp:
    def __init__(self):
        self.cfg = load_config()
        self.sct = mss.mss()

        # ---------- Settings window ----------
        self.root = tk.Tk()
        self.root.title("Lane Magnifier - Settings")
        self.root.geometry("+30+30")
        self.root.resizable(False, False)

        self.vars = {}
        self._build_settings_ui()

        # ---------- Floating preview window ----------
        self.preview = tk.Toplevel(self.root)
        self.preview.title("Magnified View (drag me anywhere)")
        self.preview.attributes("-topmost", True)
        self.preview.geometry(f"+{self.cfg['preview_x']}+{self.cfg['preview_y']}")
        self.preview_label = tk.Label(self.preview, bg="black")
        self.preview_label.pack()
        self._tk_image = None  # keep a reference so Tkinter doesn't garbage-collect it

        # ---------- Calibration overlays ----------
        self.overlay_a = CalibrationOverlay(self.root, "red")
        self.overlay_b = CalibrationOverlay(self.root, "lime")
        self.guides_on = False

        # ---------- Mouse position finder ----------
        self.mouse_finder_on = False

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._tick()          # start the preview refresh loop
        self._mouse_tick()    # start the mouse-position loop
        self.root.mainloop()

    # ---------------------------------------------------------- UI BUILD
    def _build_settings_ui(self):
        pad = dict(padx=6, pady=3)
        frame = ttk.Frame(self.root, padding=12)
        frame.grid()

        row = 0
        ttk.Label(frame, text="Lane Magnifier Settings", font=("Segoe UI", 12, "bold")).grid(
            row=row, column=0, columnspan=4, sticky="w"
        )
        row += 1

        def make_region_block(title, key, row):
            ttk.Label(frame, text=title, font=("Segoe UI", 10, "bold")).grid(
                row=row, column=0, columnspan=4, sticky="w", pady=(12, 2)
            )
            row += 1
            fields = [("X", "x"), ("Y", "y"), ("Width", "w"), ("Height", "h"), ("Rotation (deg)", "angle")]
            for label, fkey in fields:
                ttk.Label(frame, text=label).grid(row=row, column=0, sticky="e", **pad)
                var = tk.StringVar(value=str(self.cfg[key][fkey]))
                ttk.Entry(frame, textvariable=var, width=8).grid(row=row, column=1, sticky="w", **pad)
                self.vars[f"{key}.{fkey}"] = var
                row += 1
            return row

        row = make_region_block("Region A  (e.g. left lane)", "region_a", row)
        row = make_region_block("Region B  (e.g. right lane)", "region_b", row)

        ttk.Label(frame, text="Preview lane width (px)").grid(row=row, column=0, sticky="e", **pad)
        self.vars["output_width"] = tk.StringVar(value=str(self.cfg["output_width"]))
        ttk.Entry(frame, textvariable=self.vars["output_width"], width=8).grid(row=row, column=1, sticky="w", **pad)
        row += 1

        ttk.Label(frame, text="Refresh rate (FPS)").grid(row=row, column=0, sticky="e", **pad)
        self.vars["fps"] = tk.StringVar(value=str(self.cfg.get("fps", 30)))
        ttk.Entry(frame, textvariable=self.vars["fps"], width=8).grid(row=row, column=1, sticky="w", **pad)
        row += 1

        ttk.Button(frame, text="Apply Settings", command=self._apply_settings).grid(
            row=row, column=0, columnspan=2, pady=(10, 4), sticky="we"
        )
        row += 1

        self.guide_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            frame, text="Show calibration boxes on screen", variable=self.guide_var, command=self._toggle_guides
        ).grid(row=row, column=0, columnspan=3, sticky="w")
        row += 1

        self.finder_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            frame, text="Show live mouse position (to find X/Y numbers)",
            variable=self.finder_var, command=self._toggle_finder
        ).grid(row=row, column=0, columnspan=3, sticky="w")
        row += 1

        self.mouse_label = ttk.Label(frame, text="Mouse position: -")
        self.mouse_label.grid(row=row, column=0, columnspan=3, sticky="w", pady=(2, 8))
        row += 1

        help_text = (
            "How to line things up:\n"
            "1. Tick 'Show live mouse position', hover the TOP-LEFT corner of a lane\n"
            "   in your game and note the X/Y numbers shown above.\n"
            "2. Hover the BOTTOM-RIGHT corner too, then Width = right X - left X,\n"
            "   Height = bottom Y - top Y.\n"
            "3. Type those into Region A (or B) above and click 'Apply Settings'.\n"
            "4. Tick 'Show calibration boxes' to see a red/green box on your real\n"
            "   screen - nudge the numbers until the box matches the lane exactly.\n"
            "5. Untick the calibration box and just play - the small preview window\n"
            "   will mirror both lanes, rotated and stacked vertically."
        )
        ttk.Label(frame, text=help_text, justify="left", foreground="#444").grid(
            row=row, column=0, columnspan=4, sticky="w", pady=(4, 0)
        )

    # ---------------------------------------------------------- SETTINGS
    def _read_region(self, key):
        try:
            return {
                "x": int(float(self.vars[f"{key}.x"].get())),
                "y": int(float(self.vars[f"{key}.y"].get())),
                "w": int(float(self.vars[f"{key}.w"].get())),
                "h": int(float(self.vars[f"{key}.h"].get())),
                "angle": float(self.vars[f"{key}.angle"].get()),
            }
        except ValueError:
            raise ValueError(f"Please enter numbers only for {key}.")

    def _apply_settings(self):
        try:
            self.cfg["region_a"] = self._read_region("region_a")
            self.cfg["region_b"] = self._read_region("region_b")
            self.cfg["output_width"] = int(float(self.vars["output_width"].get()))
            self.cfg["fps"] = max(1, int(float(self.vars["fps"].get())))
        except ValueError as e:
            messagebox.showerror("Invalid input", str(e))
            return
        save_config(self.cfg)

    # ---------------------------------------------------------- CALIBRATION
    def _toggle_guides(self):
        self.guides_on = self.guide_var.get()
        if not self.guides_on:
            self.overlay_a.hide()
            self.overlay_b.hide()

    def _toggle_finder(self):
        self.mouse_finder_on = self.finder_var.get()
        if not self.mouse_finder_on:
            self.mouse_label.config(text="Mouse position: -")

    def _mouse_tick(self):
        if self.mouse_finder_on:
            x = self.root.winfo_pointerx()
            y = self.root.winfo_pointery()
            self.mouse_label.config(text=f"Mouse position: X={x}  Y={y}")
        if self.guides_on:
            try:
                ra = self._read_region("region_a")
                rb = self._read_region("region_b")
                self.overlay_a.show_at(ra["x"], ra["y"], ra["w"], ra["h"])
                self.overlay_b.show_at(rb["x"], rb["y"], rb["w"], rb["h"])
            except ValueError:
                pass
        self.root.after(100, self._mouse_tick)

    # ---------------------------------------------------------- CAPTURE LOOP
    def _grab_and_rotate(self, region):
        try:
            shot = self.sct.grab({
                "left": region["x"], "top": region["y"],
                "width": max(1, region["w"]), "height": max(1, region["h"]),
            })
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        except Exception:
            # if the region is off-screen or invalid, show a placeholder
            img = Image.new("RGB", (max(1, region["w"]), max(1, region["h"])), (40, 40, 40))

        angle = region.get("angle", 0)
        if angle:
            # BILINEAR is noticeably faster than BICUBIC/LANCZOS and is plenty
            # sharp for a live game overlay running at high FPS.
            img = img.rotate(-angle, expand=True, resample=Image.BILINEAR)

        target_w = max(20, int(self.cfg["output_width"]))
        ratio = target_w / img.width
        target_h = max(1, int(img.height * ratio))
        img = img.resize((target_w, target_h), Image.BILINEAR)
        return img

    def _tick(self):
        img_a = self._grab_and_rotate(self.cfg["region_a"])
        img_b = self._grab_and_rotate(self.cfg["region_b"])

        gap = self.cfg.get("gap", 12)
        total_w = img_a.width + gap + img_b.width
        total_h = max(img_a.height, img_b.height)
        combined = Image.new("RGB", (total_w, total_h), (10, 10, 10))
        combined.paste(img_a, (0, 0))
        combined.paste(img_b, (img_a.width + gap, 0))

        self._tk_image = ImageTk.PhotoImage(combined)
        self.preview_label.configure(image=self._tk_image)

        delay = int(1000 / max(1, self.cfg.get("fps", 30)))
        self.root.after(delay, self._tick)

    # ---------------------------------------------------------- SHUTDOWN
    def _on_close(self):
        save_config(self.cfg)
        self.root.destroy()


if __name__ == "__main__":
    MagnifierApp()
