import io
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

from PIL import Image, ImageTk

from phone_app import adb_bridge


class PhoneMirrorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Phone - USB Screen Control")
        self.root.geometry("460x860")

        self.serial: Optional[str] = None
        self.device_w: int = 1080
        self.device_h: int = 1920

        self.display_scale: float = 1.0
        self.display_offset_x: int = 0
        self.display_offset_y: int = 0
        self.photo_image: Optional[ImageTk.PhotoImage] = None

        self.drag_start: Optional[tuple[int, int]] = None
        self.drag_moved: bool = False
        self.running: bool = True
        self.capture_lock = threading.Lock()

        self._build_ui()
        self.refresh_devices()
        threading.Thread(target=self._capture_loop, daemon=True).start()

    def _build_ui(self) -> None:
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Device:").pack(side=tk.LEFT)
        self.device_var = tk.StringVar()
        self.device_combo = ttk.Combobox(top, textvariable=self.device_var, state="readonly", width=24)
        self.device_combo.pack(side=tk.LEFT, padx=4)
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)

        ttk.Button(top, text="Refresh", command=self.refresh_devices).pack(side=tk.LEFT, padx=2)

        self.status_var = tk.StringVar(value="Waiting for USB device...")
        ttk.Label(self.root, textvariable=self.status_var, padding=(8, 2)).pack(fill=tk.X)

        self.canvas = tk.Canvas(self.root, bg="#111111", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)

        nav = ttk.Frame(self.root, padding=6)
        nav.pack(fill=tk.X)
        ttk.Button(nav, text="Back", command=lambda: self._send_key(4)).pack(side=tk.LEFT, expand=True, padx=2)
        ttk.Button(nav, text="Home", command=lambda: self._send_key(3)).pack(side=tk.LEFT, expand=True, padx=2)
        ttk.Button(nav, text="Recents", command=lambda: self._send_key(187)).pack(side=tk.LEFT, expand=True, padx=2)
        ttk.Button(nav, text="Power", command=lambda: self._send_key(26)).pack(side=tk.LEFT, expand=True, padx=2)

        text_bar = ttk.Frame(self.root, padding=(6, 0, 6, 6))
        text_bar.pack(fill=tk.X)
        self.text_entry = ttk.Entry(text_bar)
        self.text_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.text_entry.bind("<Return>", lambda _e: self._send_text())
        ttk.Button(text_bar, text="Type", command=self._send_text).pack(side=tk.LEFT)

    def refresh_devices(self) -> None:
        try:
            adb_bridge.start_server_async()
            devices = adb_bridge.list_devices()
            ready = [serial for serial, state in devices if state == "device"]
            self.device_combo["values"] = ready

            if ready:
                if self.serial not in ready:
                    self.serial = ready[0]
                self.device_var.set(self.serial)
                self._load_device_dims()
                self.status_var.set(f"Connected: {self.serial} ({self.device_w}x{self.device_h})")
            else:
                self.serial = None
                self.device_var.set("")
                if devices:
                    states = ", ".join(f"{s}:{st}" for s, st in devices)
                    self.status_var.set(f"Check phone prompt: {states}")
                else:
                    self.status_var.set("No USB device found. Enable USB Debugging.")
        except Exception as exc:
            self.status_var.set(f"ADB error: {exc}")

    def _on_device_selected(self, _event: object) -> None:
        chosen = self.device_var.get().strip()
        if chosen:
            self.serial = chosen
            self._load_device_dims()
            self.status_var.set(f"Connected: {self.serial} ({self.device_w}x{self.device_h})")

    def _load_device_dims(self) -> None:
        if not self.serial:
            return
        try:
            self.device_w, self.device_h = adb_bridge.get_screen_size(self.serial)
        except Exception:
            self.device_w, self.device_h = 1080, 1920

    def _canvas_to_device(self, cx: int, cy: int) -> Optional[tuple[int, int]]:
        if self.display_scale <= 0:
            return None
        dx = int((cx - self.display_offset_x) / self.display_scale)
        dy = int((cy - self.display_offset_y) / self.display_scale)
        if 0 <= dx <= self.device_w and 0 <= dy <= self.device_h:
            return dx, dy
        return None

    def _on_mouse_down(self, event: tk.Event) -> None:
        coords = self._canvas_to_device(event.x, event.y)
        if coords:
            self.drag_start = coords
            self.drag_moved = False

    def _on_mouse_drag(self, event: tk.Event) -> None:
        if not self.drag_start:
            return
        coords = self._canvas_to_device(event.x, event.y)
        if coords:
            dx = abs(coords[0] - self.drag_start[0])
            dy = abs(coords[1] - self.drag_start[1])
            if dx > 12 or dy > 12:
                self.drag_moved = True

    def _on_mouse_up(self, event: tk.Event) -> None:
        if not self.serial or not self.drag_start:
            return
        end_coords = self._canvas_to_device(event.x, event.y)
        start_coords = self.drag_start
        moved = self.drag_moved
        self.drag_start = None
        self.drag_moved = False

        if not end_coords:
            return

        def worker() -> None:
            try:
                if moved:
                    adb_bridge.swipe(
                        self.serial,
                        start_coords[0],
                        start_coords[1],
                        end_coords[0],
                        end_coords[1],
                        duration_ms=220,
                    )
                else:
                    adb_bridge.tap(self.serial, end_coords[0], end_coords[1])
            except Exception as exc:
                self.root.after(0, lambda e=exc: self.status_var.set(f"Input failed: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _send_key(self, keycode: int) -> None:
        if not self.serial:
            return

        def worker() -> None:
            try:
                adb_bridge.keyevent(self.serial, keycode)
            except Exception as exc:
                self.root.after(0, lambda e=exc: self.status_var.set(f"Key failed: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _send_text(self) -> None:
        if not self.serial:
            return
        content = self.text_entry.get()
        if not content:
            return
        self.text_entry.delete(0, tk.END)

        def worker() -> None:
            try:
                adb_bridge.send_text(self.serial, content)
            except Exception as exc:
                self.root.after(0, lambda e=exc: self.status_var.set(f"Text failed: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _capture_loop(self) -> None:
        while self.running:
            serial = self.serial
            if not serial:
                time.sleep(1.0)
                continue

            if not self.capture_lock.acquire(blocking=False):
                time.sleep(0.05)
                continue

            try:
                png_bytes = adb_bridge.capture_png(serial)
                img = Image.open(io.BytesIO(png_bytes))
                self.device_w, self.device_h = img.size

                cw = max(self.canvas.winfo_width(), 100)
                ch = max(self.canvas.winfo_height(), 100)
                scale = min(cw / self.device_w, ch / self.device_h)
                nw = max(1, int(self.device_w * scale))
                nh = max(1, int(self.device_h * scale))

                resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
                self.root.after(0, self._render_frame, resized, scale, (cw - nw) // 2, (ch - nh) // 2)
            except Exception as exc:
                self.root.after(0, lambda e=exc: self.status_var.set(f"Capture error: {e}"))
                time.sleep(0.8)
            finally:
                self.capture_lock.release()

            time.sleep(0.12)

    def _render_frame(self, img: Image.Image, scale: float, ox: int, oy: int) -> None:
        if not self.running:
            return
        self.display_scale = scale
        self.display_offset_x = ox
        self.display_offset_y = oy
        self.photo_image = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(ox, oy, anchor=tk.NW, image=self.photo_image)

    def close(self) -> None:
        self.running = False
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    app = PhoneMirrorApp(root)
    root.protocol("WM_DELETE_WINDOW", app.close)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        messagebox.showerror("Phone App Error", str(exc))