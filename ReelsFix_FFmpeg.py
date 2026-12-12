#!/usr/bin/env python3
"""ReelsFix: reconvierte videos a MP4 H.264/AAC compatibles con redes sociales.
Solo usa la biblioteca estándar de Python; requiere FFmpeg en PATH o al lado del script.
"""

import os
import queue
import shutil
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


VIDEO_TYPES = [
    ("Videos", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v"),
    ("Todos los archivos", "*.*"),
]


def locate_executable(name):
    found = shutil.which(name)
    if found:
        return found
    filename = name + (".exe" if os.name == "nt" else "")
    candidate = Path(__file__).resolve().parent / filename
    return str(candidate) if candidate.is_file() else None


def hidden_console():
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def get_duration(ffprobe, video):
    if not ffprobe:
        return None
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
            capture_output=True, text=True, timeout=15,
            creationflags=hidden_console(), check=True,
        )
        return float(result.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def seconds_from_ffmpeg_time(s):
    try:
        hh, mm, ss = s.strip().split(":")
        return int(hh) * 3600 + int(mm) * 60 + float(ss)
    except (ValueError, AttributeError):
        return None


class ReelsFix(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ReelsFix · Gemini → Facebook / Instagram / TikTok")
        self.geometry("690x360")
        self.minsize(620, 350)
        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.keep_size_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Selecciona un video para comenzar.")
        self.pct_var = tk.DoubleVar(value=0.0)
        self.events = queue.Queue()
        self.process = None
        self.running = False
        self.cancel_requested = False

        wrapper = ttk.Frame(self, padding=20)
        wrapper.pack(fill="both", expand=True)
        ttk.Label(wrapper, text="Corregir videos para Reels", font=("Arial", 17, "bold")).pack(anchor="w", pady=(0, 4))
        ttk.Label(wrapper, text="Reconvierte videos de Gemini con H.264, AAC, FPS constantes y MP4 optimizado.",
                  wraplength=645).pack(anchor="w", pady=(0, 16))

        self._file_row(wrapper, "Video original", self.input_var, self.select_input)
        self._file_row(wrapper, "Guardar como", self.output_var, self.select_output)
        ttk.Checkbutton(wrapper, text="Mantener resolución original (en lugar de 1080 × 1920)",
                        variable=self.keep_size_var).pack(anchor="w", pady=(10, 4))
        ttk.Label(wrapper, text="Por defecto: 1080 × 1920, sin recortes (añade bandas si la proporción es distinta).",
                  foreground="#555555", wraplength=645).pack(anchor="w", pady=(0, 13))

        row = ttk.Frame(wrapper)
        row.pack(fill="x")
        self.start_btn = ttk.Button(row, text="▶ Convertir video", command=self.start)
        self.start_btn.pack(side="left")
        self.cancel_btn = ttk.Button(row, text="Cancelar", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=10)
        self.progress = ttk.Progressbar(row, maximum=100, variable=self.pct_var, mode="determinate")
        self.progress.pack(side="left", padx=(10, 0), fill="x", expand=True)
        ttk.Label(wrapper, textvariable=self.status_var, wraplength=645).pack(anchor="w", pady=(12, 0))
        self.after(100, self.check_events)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def _file_row(self, parent, title, variable, command):
        ttk.Label(parent, text=title, font=("Arial", 10, "bold")).pack(anchor="w")
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=(3, 9))
        ttk.Entry(r, textvariable=variable).pack(side="left", fill="x", expand=True)
        ttk.Button(r, text="Examinar…", command=command).pack(side="left", padx=(8, 0))

    def select_input(self):
        path = filedialog.askopenfilename(title="Seleccionar video original", filetypes=VIDEO_TYPES)
        if path:
            self.input_var.set(path)
            self.output_var.set(str(Path(path).with_name(Path(path).stem + "_reel_corregido.mp4")))

    def select_output(self):
        initial = self.output_var.get() or "video_reel_corregido.mp4"
        path = filedialog.asksaveasfilename(title="Guardar video MP4", defaultextension=".mp4",
                                            filetypes=[("MP4", "*.mp4")],
                                            initialfile=Path(initial).name)
        if path:
            self.output_var.set(path)

    def start(self):
        if self.running:
            return
        ffmpeg = locate_executable("ffmpeg")
        if not ffmpeg:
            messagebox.showerror("FFmpeg no encontrado", "Instala FFmpeg y agrégalo al PATH, o coloca ffmpeg.exe junto a este script.")
            return
        infile = Path(self.input_var.get().strip()).expanduser()
        outfile = Path(self.output_var.get().strip()).expanduser()
        if not infile.is_file():
            messagebox.showwarning("Video no encontrado", "Selecciona un archivo de video válido.")
            return
        if not outfile.name or outfile.suffix.lower() != ".mp4":
            messagebox.showwarning("Salida no válida", "Elige un archivo de salida con extensión .mp4")
            return
        if infile.resolve() == outfile.resolve():
            messagebox.showwarning("Archivos iguales", "El video original y el convertido deben tener nombres diferentes.")
            return
        if not outfile.parent.is_dir():
            messagebox.showwarning("Carpeta no encontrada", "La carpeta de destino no existe.")
            return
        if outfile.exists() and not messagebox.askyesno("Sobrescribir", "El archivo de salida ya existe. ¿Deseas reemplazarlo?"):
            return

        self.running = True
        self.cancel_requested = False
        self.pct_var.set(0)
        self.start_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.status_var.set("Preparando conversión…")
        threading.Thread(target=self.convert,
                         args=(ffmpeg, locate_executable("ffprobe"), infile, outfile, self.keep_size_var.get()),
                         daemon=True).start()

    def convert(self, ffmpeg, ffprobe, infile, outfile, keep_size):
        duration = get_duration(ffprobe, infile)
        # 1080x1920 sin recortar. Si el usuario lo prefiere, conserva el tamaño original.
        if keep_size:
            video_filter = "scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos,setsar=1,fps=30,format=yuv420p"
        else:
            video_filter = ("scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,"
                            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,"
                            "setsar=1,fps=30,format=yuv420p")
        cmd = [
            ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-nostats",
            "-progress", "pipe:1", "-i", str(infile),
            "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
            "-vf", video_filter, "-fps_mode", "cfr",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-profile:v", "high",
            "-maxrate", "10M", "-bufsize", "20M", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", "-f", "mp4", str(outfile),
        ]
        errors = []
        try:
            self.process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=hidden_console(),
            )
            for line in self.process.stdout:
                line = line.strip()
                if line.startswith("out_time=") and duration and duration > 0:
                    elapsed = seconds_from_ffmpeg_time(line.split("=", 1)[1])
                    if elapsed is not None:
                        pct = min(99.5, max(0.0, elapsed / duration * 100))
                        self.events.put(("progress", pct))
                elif line and "=" not in line:
                    errors.append(line)
            exit_code = self.process.wait()
            if self.cancel_requested:
                try:
                    outfile.unlink(missing_ok=True)
                except OSError:
                    pass
                self.events.put(("cancelled", None))
            elif exit_code == 0 and outfile.is_file() and outfile.stat().st_size > 0:
                self.events.put(("success", str(outfile)))
            else:
                self.events.put(("error", "\n".join(errors[-10:]) or f"FFmpeg terminó con código {exit_code}"))
        except OSError as err:
            self.events.put(("error", str(err)))
        finally:
            self.process = None

    def cancel(self):
        if self.running and not self.cancel_requested:
            self.cancel_requested = True
            self.status_var.set("Cancelando…")
            if self.process and self.process.poll() is None:
                self.process.terminate()

    def check_events(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "progress":
                    self.pct_var.set(value)
                    self.status_var.set(f"Convirtiendo… {value:.0f}%")
                else:
                    self.running = False
                    self.start_btn.config(state="normal")
                    self.cancel_btn.config(state="disabled")
                    if kind == "success":
                        self.pct_var.set(100)
                        self.status_var.set("Conversión completada correctamente.")
                        messagebox.showinfo("Video listo", f"Video convertido correctamente:\n\n{value}")
                    elif kind == "cancelled":
                        self.pct_var.set(0)
                        self.status_var.set("Conversión cancelada.")
                    elif kind == "error":
                        self.status_var.set("No se pudo convertir el archivo.")
                        messagebox.showerror("Error de FFmpeg", str(value))
        except queue.Empty:
            pass
        self.after(100, self.check_events)

    def close(self):
        if self.running and not messagebox.askyesno("Cerrar", "Hay una conversión en curso. ¿Cancelar y salir?"):
            return
        if self.running:
            self.cancel()
        self.destroy()


if __name__ == "__main__":
    ReelsFix().mainloop()
