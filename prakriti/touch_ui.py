#!/usr/bin/env python3
"""Prakriti 480x320 touchscreen UI. FastAPI owns the only Picamera2 instance."""
import io
import threading
import time
import tkinter as tk
from tkinter import messagebox
from queue import Queue, Empty

import requests
from PIL import Image, ImageTk

API = "http://127.0.0.1:8000"


class PrakritiTouchUI:
    def __init__(self, root):
        self.root = root
        root.title("Prakriti")
        root.geometry("480x320")
        root.resizable(False, False)
        root.configure(bg="#101b2b")
        self.http = requests.Session()
        self.stop_event = threading.Event()
        self.frames = Queue(maxsize=1)
        self.photo = None
        self.busy = False
        self.page = "patients"
        self.patient_id = None
        self.patient_name = None
        self.image_type = "palmar"
        self.data = {"images": [], "count": 0, "max_images": 3, "zoom": 1.5}
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._start_stream()
        self._sync()
        root.after(100, self._draw_frame)

    def _build(self):
        top = tk.Frame(self.root, bg="#101b2b")
        top.pack(fill="x", padx=9, pady=4)
        tk.Label(top, text="PRAKRITI", bg="#101b2b", fg="white",
                 font=("DejaVu Sans", 15, "bold")).pack(side="left")
        self.connection = tk.Label(top, text="Connecting…", bg="#101b2b",
                                   fg="#fbbf24", font=("DejaVu Sans", 8))
        self.connection.pack(side="right")

        nav = tk.Frame(self.root, bg="#17263a")
        nav.pack(fill="x", padx=8, pady=2)
        self.cap_tab = tk.Button(nav, text="CAPTURE", command=lambda: self.show("capture"),
                                 bg="#2563eb", fg="white", relief="flat")
        self.cap_tab.pack(side="left", expand=True, fill="x", padx=2, pady=2)
        self.res_tab = tk.Button(nav, text="RESULTS", command=lambda: self.show("results"),
                                 bg="#334155", fg="white", relief="flat")
        self.res_tab.pack(side="left", expand=True, fill="x", padx=2, pady=2)
        self.patient_tab = tk.Button(nav, text="PATIENTS", command=lambda: self.show("patients"),
                                     bg="#334155", fg="white", relief="flat")
        self.patient_tab.pack(side="left", expand=True, fill="x", padx=2, pady=2)

        self.patient_page = tk.Frame(self.root, bg="#101b2b")
        tk.Label(self.patient_page, text="PATIENT REGISTRATION", bg="#101b2b", fg="white",
                 font=("DejaVu Sans", 11, "bold")).pack(anchor="w", padx=9, pady=4)
        self.patient_name_entry = tk.Entry(self.patient_page, font=("DejaVu Sans", 11))
        self.patient_name_entry.pack(fill="x", padx=9, pady=3)
        self.patient_name_entry.insert(0, "Patient name - tap to type")
        self.patient_name_entry.bind("<Button-1>", lambda e: self._keyboard(self.patient_name_entry, False))
        self.patient_age_entry = tk.Entry(self.patient_page, font=("DejaVu Sans", 11))
        self.patient_age_entry.pack(fill="x", padx=9, pady=3)
        self.patient_age_entry.insert(0, "Age")
        self.patient_age_entry.bind("<Button-1>", lambda e: self._keyboard(self.patient_age_entry, True))
        tk.Button(self.patient_page, text="REGISTER NEW PATIENT", command=self.register_patient,
                  bg="#16a34a", fg="white", relief="flat", height=2).pack(fill="x", padx=9, pady=3)
        tk.Label(self.patient_page, text="EXISTING PATIENTS · TAP TO SELECT", bg="#101b2b", fg="#cbd5e1").pack(anchor="w", padx=9)
        self.patient_list = tk.Frame(self.patient_page, bg="#101b2b")
        self.patient_list.pack(fill="both", expand=True, padx=9, pady=2)

        self.capture_page = tk.Frame(self.root, bg="#101b2b")
        self.preview = tk.Label(self.capture_page, text="Starting camera preview…",
                                bg="#0b1220", fg="#cbd5e1", height=8)
        self.preview.pack(fill="x", padx=8, pady=3)

        zrow = tk.Frame(self.capture_page, bg="#101b2b")
        zrow.pack(fill="x", padx=10)
        tk.Label(zrow, text="ZOOM", bg="#101b2b", fg="#cbd5e1").pack(side="left")
        self.zoom_label = tk.Label(zrow, text="1.5×", bg="#101b2b", fg="white")
        self.zoom_label.pack(side="right")
        self.zoom = tk.DoubleVar(value=1.5)
        self.zoom_scale = tk.Scale(self.capture_page, from_=1, to=3, resolution=.1,
                                   orient="horizontal", showvalue=False, variable=self.zoom,
                                   command=self._zoom_changed, bg="#101b2b", fg="white",
                                   troughcolor="#334155", highlightthickness=0, bd=0,
                                   sliderlength=18, length=440)
        self.zoom_scale.pack(fill="x", padx=10)
        self.position_btn = tk.Button(self.capture_page, text="POSITION: PALMAR  ▼", command=self.next_position,
                                      bg="#334155", fg="white", relief="flat")
        self.position_btn.pack(fill="x", padx=9, pady=2)

        buttons = tk.Frame(self.capture_page, bg="#101b2b")
        buttons.pack(fill="x", padx=7, pady=3)
        self.capture_btn = tk.Button(buttons, text="CAPTURE", command=self.capture,
                                     bg="#16a34a", fg="white", relief="flat",
                                     font=("DejaVu Sans", 10, "bold"), height=2)
        self.capture_btn.pack(side="left", expand=True, fill="x", padx=2)
        self.analyse_btn = tk.Button(buttons, text="ANALYSE", command=self.analyse,
                                     bg="#2563eb", fg="white", relief="flat",
                                     font=("DejaVu Sans", 10, "bold"), height=2)
        self.analyse_btn.pack(side="left", expand=True, fill="x", padx=2)
        self.clear_btn = tk.Button(buttons, text="CLEAR", command=self.clear,
                                   bg="#475569", fg="white", relief="flat",
                                   font=("DejaVu Sans", 10, "bold"), height=2)
        self.clear_btn.pack(side="left", expand=True, fill="x", padx=2)
        self.count_label = tk.Label(self.capture_page, text="0 / 3 images",
                                    bg="#101b2b", fg="#cbd5e1",
                                    font=("DejaVu Sans", 8))
        self.count_label.pack()

        self.results_page = tk.Frame(self.root, bg="#101b2b")
        tk.Label(self.results_page, text="ASSESSMENT RESULTS", bg="#101b2b",
                 fg="white", font=("DejaVu Sans", 12, "bold")).pack(anchor="w", padx=9, pady=5)
        self.result_box = tk.Text(self.results_page, bg="#17263a", fg="#e2e8f0",
                                  wrap="word", relief="flat", font=("DejaVu Sans", 9),
                                  padx=8, pady=6)
        self.result_box.pack(fill="both", expand=True, padx=8, pady=3)
        export_row = tk.Frame(self.results_page, bg="#101b2b")
        export_row.pack(fill="x", padx=7, pady=2)
        tk.Button(export_row, text="ORIGINALS ZIP", command=lambda: self.export_zip("originals"),
                  bg="#475569", fg="white", relief="flat").pack(side="left", expand=True, fill="x", padx=2)
        tk.Button(export_row, text="COMPLETE ZIP", command=lambda: self.export_zip("complete"),
                  bg="#475569", fg="white", relief="flat").pack(side="left", expand=True, fill="x", padx=2)
        tk.Button(self.results_page, text="BACK TO CAPTURE",
                  command=lambda: self.show("capture"), bg="#2563eb",
                  fg="white", relief="flat", height=2).pack(fill="x", padx=8, pady=3)

        self.status = tk.Label(self.root, text="Ready", bg="#101b2b",
                               fg="#94a3b8", anchor="w", font=("DejaVu Sans", 7))
        self.status.pack(fill="x", padx=10, pady=2)
        self.show("patients")

    def show(self, page):
        self.page = page
        self.capture_page.pack_forget()
        self.results_page.pack_forget()
        self.patient_page.pack_forget()
        if page == "capture": self.capture_page.pack(fill="both", expand=True)
        elif page == "results": self.results_page.pack(fill="both", expand=True)
        else: self.patient_page.pack(fill="both", expand=True); self.load_patients()
        self.cap_tab.configure(bg="#2563eb" if page == "capture" else "#334155")
        self.res_tab.configure(bg="#2563eb" if page == "results" else "#334155")
        self.patient_tab.configure(bg="#2563eb" if page == "patients" else "#334155")
        if page == "results": self._render_results()

    def _api(self, method, path, **kwargs):
        response = self.http.request(method, API + path, timeout=kwargs.pop("timeout", 25), **kwargs)
        response.raise_for_status()
        return response.json() if response.content else {}

    def _start_stream(self):
        def worker():
            while not self.stop_event.is_set():
                try:
                    with requests.get(API + "/api/camera/stream", stream=True,
                                      timeout=(5,  None)) as r:
                        r.raise_for_status()
                        buf = bytearray()
                        for chunk in r.iter_content(2048):
                            if self.stop_event.is_set():
                                break
                            if not chunk:
                                continue
                            buf.extend(chunk)
                            start = buf.find(b"\xff\xd8")
                            end = buf.find(b"\xff\xd9", start + 2) if start >= 0 else -1
                            if start >= 0 and end >= 0:
                                jpg = bytes(buf[start:end + 2])
                                del buf[:end + 2]
                                try:
                                    im = Image.open(io.BytesIO(jpg)).convert("RGB")
                                    im.thumbnail((440, 145))
                                    if self.frames.full():
                                        try: self.frames.get_nowait()
                                        except Empty: pass
                                    self.frames.put_nowait(im.copy())
                                except Exception:
                                    pass
                except Exception as exc:
                    if not self.stop_event.is_set():
                        self.root.after(0, lambda e=str(exc): self._set_status("Camera stream: " + e))
                        time.sleep(2)

        threading.Thread(target=worker, daemon=True).start()

    def _draw_frame(self):
        try:
            while True:
                im = self.frames.get_nowait()
                self.photo = ImageTk.PhotoImage(im)
                self.preview.configure(image=self.photo, text="", height=145)
                self.connection.configure(text="Backend / camera connected", fg="#86efac")
        except Empty:
            pass
        if not self.stop_event.is_set():
            self.root.after(100, self._draw_frame)

    def _sync(self):
        def worker():
            try:
                data = self._api("GET", "/api/session", timeout=5)
                self.root.after(0, lambda d=data: self._apply(d))
                status = self._api("GET", "/api/status", timeout=5)
                self.root.after(0, lambda s=status: self.connection.configure(
                    text=("Models ready" if s.get("model_loaded") else "Backend connected"),
                    fg="#86efac"))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self.connection.configure(
                    text="Backend offline", fg="#fca5a5"))
                self.root.after(0, lambda e=str(exc): self._set_status(e))
            if not self.stop_event.is_set():
                self.root.after(1000, self._sync)
        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, data):
        self.data = data
        count = data.get("count", len(data.get("images", [])))
        maximum = data.get("max_images", 3)
        self.count_label.configure(text=f"{count} / {maximum} images")
        has_position = any(x.get("image_type") == self.image_type for x in data.get("images", []))
        self.capture_btn.configure(state="disabled" if (count >= maximum and not has_position) or self.busy else "normal")
        self.analyse_btn.configure(state="normal" if count and not self.busy else "disabled")
        self.clear_btn.configure(state="normal" if count and not self.busy else "disabled")
        if self.page == "results":
            self._render_results()

    def _zoom_changed(self, value):
        level = round(float(value), 1)
        self.zoom_label.configure(text=f"{level:.1f}×")
        if hasattr(self, "_zoom_after"):
            self.root.after_cancel(self._zoom_after)
        self._zoom_after = self.root.after(350, lambda: self._post_zoom(level))

    def _post_zoom(self, level):
        def worker():
            try: self._api("POST", "/api/camera/zoom", json={"zoom": level})
            except Exception as exc: self.root.after(0, lambda e=str(exc): self._set_status(e))
        threading.Thread(target=worker, daemon=True).start()

    def _set_busy(self, value, message=None):
        self.busy = value
        if message: self._set_status(message)
        state = "disabled" if value else "normal"
        self.capture_btn.configure(state=state)
        self.analyse_btn.configure(state=state)
        self.clear_btn.configure(state=state)
        self.zoom_scale.configure(state=state)
        if not value:
            self._apply(self.data)

    def next_position(self):
        order = ["palmar", "dorsal", "lateral"]
        self.image_type = order[(order.index(self.image_type) + 1) % len(order)]
        self.position_btn.configure(text="POSITION: " + self.image_type.upper() + "  ▼")

    def _keyboard(self, entry, numeric=False):
        win = tk.Toplevel(self.root)
        win.title("On-screen keyboard")
        win.configure(bg="#17263a")
        win.geometry("470x245+5+35")
        win.transient(self.root)
        if entry.get() in ("Patient name - tap to type", "Age"):
            entry.delete(0, "end")
        keys = [["1","2","3","4","5","6","7","8","9","0"]] if numeric else [
            list("QWERTYUIOP"), list("ASDFGHJKL"), list("ZXCVBNM")]
        for row in keys:
            frame = tk.Frame(win, bg="#17263a"); frame.pack(fill="x", pady=2)
            for key in row:
                tk.Button(frame, text=key, command=lambda k=key: (entry.insert("end", k.lower() if not numeric else k)),
                          bg="#334155", fg="white", width=3, height=2).pack(side="left", expand=True, fill="x", padx=1)
        actions = tk.Frame(win, bg="#17263a"); actions.pack(fill="x", pady=3)
        tk.Button(actions, text="SPACE", command=lambda: entry.insert("end", " "), bg="#475569", fg="white").pack(side="left", expand=True, fill="x", padx=2)
        tk.Button(actions, text="⌫", command=lambda: entry.delete(max(0, len(entry.get())-1), "end"), bg="#475569", fg="white").pack(side="left", expand=True, fill="x", padx=2)
        tk.Button(actions, text="DONE", command=win.destroy, bg="#16a34a", fg="white").pack(side="left", expand=True, fill="x", padx=2)

    def load_patients(self):
        def worker():
            try:
                rows=self._api("GET", "/api/patients", timeout=8).get("patients", [])
                self.root.after(0, lambda r=rows: self._show_patients(r))
            except Exception as exc: self.root.after(0, lambda e=str(exc): self._set_status(e))
        threading.Thread(target=worker, daemon=True).start()

    def _show_patients(self, rows):
        for w in self.patient_list.winfo_children(): w.destroy()
        for patient in rows:
            row=tk.Frame(self.patient_list,bg="#101b2b");row.pack(fill="x",pady=1)
            tk.Button(row,text=f"{patient['name']} · {patient['patient_id']}",
                      command=lambda p=patient:self.select_patient(p),bg="#334155",fg="white",
                      relief="flat",anchor="w").pack(side="left",fill="x",expand=True)
            tk.Button(row,text="HISTORY",command=lambda p=patient:self.show_patient_history(p),
                      bg="#475569",fg="white",relief="flat").pack(side="right",padx=2)
            tk.Button(row,text="DELETE",command=lambda p=patient:self.delete_patient(p),
                      bg="#9f3b32",fg="white",relief="flat").pack(side="right",padx=2)

    def register_patient(self):
        name=self.patient_name_entry.get().strip(); age=self.patient_age_entry.get().strip()
        if not name or name.startswith("Patient name") or not age.isdigit():
            self._set_status("Enter patient name and valid age"); return
        def worker():
            try:
                p=self._api("POST", "/api/patients", json={"name":name,"age":int(age)})
                self.root.after(0, lambda: self.select_patient(p))
            except Exception as exc: self.root.after(0, lambda e=str(exc): self._set_status("Registration: "+e))
        threading.Thread(target=worker, daemon=True).start()

    def show_patient_history(self, patient):
        def worker():
            try:
                data=self._api("GET", "/api/patients/"+patient["patient_id"]+"/history")
                lines=["PATIENT HISTORY",patient["name"],patient["patient_id"],""]
                for item in data.get("assessments",[]):
                    lines += [item.get("created_at", ""),"Dominant Prakriti: "+str(item.get("dominant_prakriti") or "Not analysed"),f"Images: {item.get('image_count',0)}/3"]
                    for name,value in item.get("average_probabilities",{}).items():lines.append(f"{name}: {float(value):.1f}%")
                    lines.append("")
                self.root.after(0,lambda:self._show_history_text("\n".join(lines)))
            except Exception as exc:self.root.after(0,lambda e=str(exc):self._set_status(e))
        threading.Thread(target=worker,daemon=True).start()

    def _show_history_text(self, text):
        self.show("results")
        self.result_box.configure(state="normal");self.result_box.delete("1.0","end");self.result_box.insert("1.0",text);self.result_box.configure(state="disabled")

    def delete_patient(self, patient):
        if not messagebox.askyesno("Delete patient", f"Delete {patient['name']} and all assessment history?"):
            return
        def worker():
            try:
                self._api("DELETE", "/api/patients/" + patient["patient_id"])
                if self.patient_id == patient["patient_id"]: self.patient_id=None; self.patient_name=None
                self.root.after(0, self.load_patients)
                self.root.after(0, lambda:self._set_status("Patient and assessment history deleted"))
            except Exception as exc:self.root.after(0,lambda e=str(exc):self._set_status(e))
        threading.Thread(target=worker,daemon=True).start()

    def select_patient(self, patient):
        def worker():
            try:
                s=self._api("POST", "/api/session/start", json={"patient_id":patient["patient_id"]})
                self.patient_id=patient["patient_id"]; self.patient_name=patient["name"]
                self.root.after(0, lambda: (self._set_status("Selected "+self.patient_id), self.show("capture"), self._sync()))
            except Exception as exc: self.root.after(0, lambda e=str(exc): self._set_status(e))
        threading.Thread(target=worker, daemon=True).start()

    def capture(self):
        if self.busy or (self.data.get("count", 0) >= 3 and not any(x.get("image_type") == self.image_type for x in self.data.get("images", []))):
            return
        if not self.patient_id:
            self.show("patients"); self._set_status("Register or select a patient first"); return
        self._set_busy(True, "Capturing…")
        def worker():
            try:
                self._api("POST", "/api/camera/capture", json={"image_type": self.image_type}, timeout=45)
                self.root.after(0, lambda: self._set_status("Image captured"))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self._set_status("Capture failed: " + e))
            finally:
                self.root.after(0, lambda: self._set_busy(False))
                self.root.after(0, self._sync)
        threading.Thread(target=worker, daemon=True).start()

    def analyse(self):
        if self.busy:
            return
        images = list(self.data.get("images", []))
        if len(images) != 3 or {x.get("image_type") for x in images} != {"palmar", "dorsal", "lateral"}:
            self._set_status("Capture Palmar, Dorsal and Lateral images first")
            return
        self._set_busy(True, "Analysing on Raspberry Pi…")
        self.show("results")
        def worker():
            try:
                for item in images:
                    if item.get("status") != "done":
                        from urllib.parse import quote
                        self._api("POST", "/api/predict/" + quote(item["filename"], safe=""), timeout=600)
                        self.root.after(0, self._sync)
                self.root.after(0, lambda: self._set_status("Analysis complete"))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self._set_status("Analysis failed: " + e))
            finally:
                self.root.after(0, lambda: self._set_busy(False))
                self.root.after(0, self._sync)
                self.root.after(0, self._render_results)
        threading.Thread(target=worker, daemon=True).start()

    def clear(self):
        if self.busy:
            return
        self._set_busy(True, "Clearing session…")
        def worker():
            try:
                self._api("DELETE", "/api/session")
                self.root.after(0, lambda: self._set_status("Session cleared"))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self._set_status("Clear failed: " + e))
            finally:
                self.root.after(0, lambda: self._set_busy(False))
                self.root.after(0, self._sync)
        threading.Thread(target=worker, daemon=True).start()

    def export_zip(self, export_type):
        if not self.patient_id:
            self._set_status("Select a patient first")
            return
        self._set_status("Preparing " + export_type + " ZIP…")
        def worker():
            try:
                data = self.http.post(API + "/api/local-export",
                    json={"patient_id": self.patient_id, "session_id": self.data.get("session_id"), "export_type": export_type}, timeout=60)
                data.raise_for_status()
                from pathlib import Path
                folder = Path.home() / "prakriti_exports"
                folder.mkdir(exist_ok=True)
                path = folder / f"prakriti_{self.patient_id}_{export_type}.zip"
                path.write_bytes(data.content)
                self.root.after(0, lambda: self._set_status("Saved ZIP: " + str(path)))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self._set_status("Export failed: " + e))
        threading.Thread(target=worker, daemon=True).start()

    def _render_results(self):
        lines = []
        images = self.data.get("images", [])
        if not images:
            lines.append("No images yet. Capture forearm images first.")
        dominant=self.data.get("dominant_prakriti")
        if dominant:
            lines += ["", "DOMINANT PRAKRITI: " + dominant, "Average internal probabilities:"]
            for name,value in self.data.get("average_probabilities",{}).items(): lines.append(f"  {name}: {float(value):.1f}%")
            lines += ["", "DIETARY GUIDANCE", "Use the category-wise dietary guidance for " + dominant + " shown in the browser results page."]
        for i, item in enumerate(images, 1):
            lines += [f"IMAGE {i}", f"Status: {item.get('status', 'ready').upper()}"]
            if item.get("error"):
                lines.append("Error: " + str(item["error"]))
            result = item.get("result")
            if isinstance(result, dict):
                lines.extend(self._flatten(result))
            lines.append("")
        self.result_box.configure(state="normal")
        self.result_box.delete("1.0", "end")
        self.result_box.insert("1.0", "\n".join(lines))
        self.result_box.configure(state="disabled")

    @classmethod
    def _flatten(cls, obj, depth=0):
        out = []
        if depth > 2: return out
        for key, value in obj.items():
            if key in {"captured_image_url", "image_url"}: continue
            label = str(key).replace("_", " ").title()
            if isinstance(value, dict):
                out.append(label + ":")
                out.extend("  " + x for x in cls._flatten(value, depth + 1))
            elif isinstance(value, list):
                out.append(f"{label}: " + ", ".join(map(str, value[:5])))
            else:
                out.append(f"{label}: {value}")
        return out[:18]

    def _set_status(self, text):
        self.status.configure(text=text)

    def close(self):
        self.stop_event.set()
        try: self.http.close()
        except Exception: pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    PrakritiTouchUI(root)
    root.mainloop()
