# -*- coding: utf-8 -*-
"""
stego — прячет файлы внутри картинок.

Запуск:  python app.py
"""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import stego

BG = "#161a21"        # фон окна
CARD = "#1e242e"      # поверхность вкладок и полосы состояния
FIELD = "#141920"     # поля ввода — темнее поверхности, чтобы читались как «углубление»
TEXT = "#e6ebf2"
MUTED = "#8b96a5"
ACCENT = "#4d86f7"
ACCENT_DARK = "#3c6fd6"
GREEN = "#3ecf8e"
RED = "#ff6b63"
ORANGE = "#f0a836"
BORDER = "#2c3542"
RAISED = "#2a323d"    # обычные кнопки
RAISED_HOVER = "#333d4a"

FONT = "Segoe UI"
F_TITLE = (FONT, 17, "bold")
F_HEAD = (FONT, 10, "bold")
F_BODY = (FONT, 10)
F_SMALL = (FONT, 9)
F_BIG = (FONT, 12, "bold")

IMAGES = [("Изображения", "*.png *.bmp *.tif *.tiff *.jpg *.jpeg *.webp"),
          ("Все файлы", "*.*")]
LOSSLESS_ONLY = [("PNG", "*.png"), ("BMP", "*.bmp"), ("TIFF", "*.tiff")]


def button(parent, text, command, *, kind="normal", **kwargs) -> tk.Button:
    styles = {
        "accent": dict(bg=ACCENT, fg="#ffffff", active=ACCENT_DARK),
        "ghost": dict(bg=CARD, fg=TEXT, active=RAISED),
        "normal": dict(bg=RAISED, fg=TEXT, active=RAISED_HOVER),
    }
    style = styles[kind]
    return tk.Button(parent, text=text, command=command,
                     font=kwargs.pop("font", F_BODY), bg=style["bg"], fg=style["fg"],
                     activebackground=style["active"], activeforeground=style["fg"],
                     disabledforeground="#5a6472", relief="flat", bd=0,
                     highlightthickness=1 if kind == "ghost" else 0,
                     highlightbackground=BORDER, cursor="hand2",
                     padx=12, pady=7, **kwargs)


class FilePicker(tk.Frame):
    """Строка «подпись + выбранный файл + кнопка обзора»."""

    def __init__(self, parent, caption: str, hint: str, command):
        super().__init__(parent, bg=CARD)
        tk.Label(self, text=caption, font=F_HEAD, bg=CARD, fg=TEXT,
                 anchor="w").pack(fill="x")
        tk.Label(self, text=hint, font=F_SMALL, bg=CARD, fg=MUTED, anchor="w",
                 justify="left", wraplength=430).pack(fill="x", pady=(1, 5))

        row = tk.Frame(self, bg=CARD)
        row.pack(fill="x")
        self.label = tk.Label(row, text="не выбрано", font=F_SMALL, bg=FIELD,
                              fg=MUTED, anchor="w", padx=10, pady=8,
                              highlightthickness=1, highlightbackground=BORDER)
        self.label.pack(side="left", fill="x", expand=True)
        button(row, "Обзор…", command).pack(side="left", padx=(6, 0))

        self.path: Path | None = None

    def set(self, path: str | Path, extra: str = "") -> None:
        self.path = Path(path)
        text = self.path.name + (f"   ·   {extra}" if extra else "")
        self.label.config(text=text, fg=TEXT)

    def clear(self) -> None:
        self.path = None
        self.label.config(text="не выбрано", fg=MUTED)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("stego — файлы внутри картинок")
        self.geometry("640x760")
        self.minsize(600, 700)
        self.configure(bg=BG)

        self._init_styles()
        self._build()
        self.after(10, self._dark_title_bar)

    def _dark_title_bar(self) -> None:
        """
        Красит рамку окна в тёмный.

        Tkinter рисует только содержимое, заголовок остаётся системным — на
        тёмном интерфейсе светлая полоса сверху выглядит чужеродно. Атрибут 20
        появился в Windows 10 сборки 1809, на более ранних работает 19.
        """
        try:
            from ctypes import byref, c_int, windll

            handle = windll.user32.GetParent(self.winfo_id())
            for attribute in (20, 19):
                if windll.dwmapi.DwmSetWindowAttribute(
                        handle, attribute, byref(c_int(1)), 4) == 0:
                    break
        except Exception:
            pass  # не Windows или старая сборка — не критично

    def _init_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=0)
        style.configure("TNotebook.Tab", background="#232a34", foreground=MUTED,
                        padding=(24, 10), font=F_HEAD, borderwidth=0)
        style.map("TNotebook.Tab",
                  background=[("selected", CARD)],
                  foreground=[("selected", ACCENT), ("active", TEXT)])
        style.configure("Fill.Horizontal.TProgressbar", background=ACCENT,
                        troughcolor=FIELD, borderwidth=0, thickness=6)

    def _build(self) -> None:
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=18, pady=(14, 10))
        tk.Label(header, text="stego", font=F_TITLE, bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(header, text="Прячет любой файл внутрь картинки. На вид она не меняется.",
                 font=F_SMALL, bg=BG, fg=MUTED).pack(anchor="w")

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=14)

        hide_tab = tk.Frame(notebook, bg=CARD, padx=18, pady=18)
        show_tab = tk.Frame(notebook, bg=CARD, padx=18, pady=18)
        notebook.add(hide_tab, text="  Спрятать  ")
        notebook.add(show_tab, text="  Достать  ")

        self._build_hide(hide_tab)
        self._build_extract(show_tab)

        bar = tk.Frame(self, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        bar.pack(fill="x", side="bottom")
        self.status = tk.Label(bar, text="Выберите картинку и файл, который нужно спрятать.",
                               font=F_BODY, bg=CARD, fg=MUTED, anchor="w",
                               justify="left", wraplength=600)
        self.status.pack(fill="x", padx=16, pady=10)

    # ------------------------------------------------------------------
    # Вкладка «Спрятать»
    # ------------------------------------------------------------------

    def _build_hide(self, parent: tk.Frame) -> None:
        self.carrier = FilePicker(
            parent, "1. Картинка-контейнер",
            "Чем больше разрешение, тем крупнее файл в неё поместится.",
            self._pick_carrier)
        self.carrier.pack(fill="x")

        self.fill = ttk.Progressbar(parent, style="Fill.Horizontal.TProgressbar",
                                    maximum=1000)
        self.fill.pack(fill="x", pady=(10, 3))
        self.fill_label = tk.Label(parent, text="", font=F_SMALL, bg=CARD, fg=MUTED,
                                   anchor="w")
        self.fill_label.pack(fill="x")

        self.secret = FilePicker(
            parent, "2. Что спрятать",
            "Любой файл: документ, архив, другая картинка.",
            self._pick_secret)
        self.secret.pack(fill="x", pady=(16, 0))

        pass_box = tk.Frame(parent, bg=CARD)
        pass_box.pack(fill="x", pady=(16, 0))
        tk.Label(pass_box, text="3. Пароль (необязательно)", font=F_HEAD, bg=CARD,
                 fg=TEXT, anchor="w").pack(fill="x")
        tk.Label(pass_box, text="С паролем содержимое ещё и шифруется. Забудете — "
                                "достать будет нельзя.",
                 font=F_SMALL, bg=CARD, fg=MUTED, anchor="w",
                 justify="left", wraplength=430).pack(fill="x", pady=(1, 5))

        self.pass_var = tk.StringVar()
        self.pass_entry = tk.Entry(pass_box, textvariable=self.pass_var, font=F_BODY,
                                   relief="flat", bg=FIELD, fg=TEXT, show="●",
                                   highlightthickness=1, highlightbackground=BORDER,
                                   highlightcolor=ACCENT, insertbackground=TEXT)
        self.pass_entry.pack(fill="x", ipady=7)
        self.show_pass = tk.BooleanVar(value=False)
        tk.Checkbutton(pass_box, text="Показать пароль", variable=self.show_pass,
                       command=lambda: self.pass_entry.config(
                           show="" if self.show_pass.get() else "●"),
                       font=F_SMALL, bg=CARD, fg=MUTED, activebackground=CARD,
                       selectcolor=FIELD, anchor="w", bd=0, highlightthickness=0,
                       cursor="hand2").pack(fill="x", pady=(4, 0))

        self.hide_btn = button(parent, "Спрятать в картинку", self._on_hide,
                               kind="accent", font=F_BIG)
        self.hide_btn.pack(fill="x", pady=(20, 0))

        tk.Label(parent, text="Результат сохраняется в PNG. Пересохранение в JPEG "
                              "уничтожает вложение — сжатие затирает младшие биты.",
                 font=F_SMALL, bg=CARD, fg=MUTED, anchor="w", justify="left",
                 wraplength=430).pack(fill="x", pady=(12, 0))

    def _pick_carrier(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Картинка-контейнер",
                                          filetypes=IMAGES)
        if not path:
            return
        try:
            room = stego.capacity_bytes(path)
        except Exception as error:
            self._say(f"Не удалось прочитать картинку: {error}", RED)
            return
        self.carrier.set(path, f"вместит {stego.human_size(room)}")
        self._refresh_fill()

    def _pick_secret(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Файл, который прячем")
        if not path:
            return
        size = Path(path).stat().st_size
        self.secret.set(path, stego.human_size(size))
        self._refresh_fill()

    def _refresh_fill(self) -> None:
        """Показывает, какую долю ёмкости займёт файл."""
        if self.carrier.path is None:
            return
        room = stego.capacity_bytes(self.carrier.path)
        if self.secret.path is None:
            self.fill["value"] = 0
            self.fill_label.config(text=f"Свободно: {stego.human_size(room)}", fg=MUTED)
            return

        need = self.secret.path.stat().st_size
        share = min(need / room, 1.0) if room else 1.0
        self.fill["value"] = int(share * 1000)
        if need > room:
            self.fill_label.config(
                text=f"Не влезает: нужно {stego.human_size(need)}, "
                     f"есть {stego.human_size(room)}", fg=RED)
        else:
            self.fill_label.config(
                text=f"Займёт {share * 100:.1f}% ёмкости "
                     f"({stego.human_size(need)} из {stego.human_size(room)})", fg=MUTED)

    def _on_hide(self) -> None:
        if self.carrier.path is None:
            return self._say("Сначала выберите картинку-контейнер.", ORANGE)
        if self.secret.path is None:
            return self._say("Выберите файл, который нужно спрятать.", ORANGE)

        suggested = f"{self.carrier.path.stem}_stego.png"
        output = filedialog.asksaveasfilename(
            parent=self, title="Куда сохранить результат", defaultextension=".png",
            initialfile=suggested, filetypes=LOSSLESS_ONLY)
        if not output:
            return

        self._busy(True, "Прячу…")
        threading.Thread(target=self._do_hide, args=(output,), daemon=True).start()

    def _do_hide(self, output: str) -> None:
        try:
            info = stego.hide(self.carrier.path, self.secret.path, output,
                              self.pass_var.get())
        except stego.StegoError as error:
            self.after(0, self._done_hide, None, str(error))
        except Exception as error:
            self.after(0, self._done_hide, None, f"{type(error).__name__}: {error}")
        else:
            self.after(0, self._done_hide, info, None)

    def _done_hide(self, info: dict | None, error: str | None) -> None:
        self._busy(False)
        if error:
            self._say(error, RED)
            return
        lock = " и зашифровано" if info["encrypted"] else ""
        self._say(f"Готово{lock}: {Path(info['output']).name}\n"
                  f"Занято {info['used_bits'] / info['capacity'] * 100:.1f}% ёмкости. "
                  f"Картинка визуально не изменилась.", GREEN)

    # ------------------------------------------------------------------
    # Вкладка «Достать»
    # ------------------------------------------------------------------

    def _build_extract(self, parent: tk.Frame) -> None:
        self.container = FilePicker(
            parent, "1. Картинка с вложением",
            "Та самая, что получилась после «Спрятать».",
            self._pick_container)
        self.container.pack(fill="x")

        self.verdict = tk.Label(parent, text="", font=F_SMALL, bg=CARD, fg=MUTED,
                                anchor="w", justify="left", wraplength=430)
        self.verdict.pack(fill="x", pady=(8, 0))

        pass_box = tk.Frame(parent, bg=CARD)
        pass_box.pack(fill="x", pady=(16, 0))
        tk.Label(pass_box, text="2. Пароль, если он был", font=F_HEAD, bg=CARD,
                 fg=TEXT, anchor="w").pack(fill="x", pady=(0, 5))
        self.pass2_var = tk.StringVar()
        entry = tk.Entry(pass_box, textvariable=self.pass2_var, font=F_BODY,
                         relief="flat", bg=FIELD, fg=TEXT, show="●",
                         highlightthickness=1, highlightbackground=BORDER,
                         highlightcolor=ACCENT, insertbackground=TEXT)
        entry.pack(fill="x", ipady=7)
        entry.bind("<Return>", lambda _: self._on_extract())

        self.extract_btn = button(parent, "Достать файл", self._on_extract,
                                  kind="accent", font=F_BIG)
        self.extract_btn.pack(fill="x", pady=(20, 0))

        tk.Label(parent, text="Файл сохранится под своим исходным именем. "
                              "Если такой уже есть, к имени добавится номер.",
                 font=F_SMALL, bg=CARD, fg=MUTED, anchor="w", justify="left",
                 wraplength=430).pack(fill="x", pady=(12, 0))

    def _pick_container(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Картинка с вложением",
                                          filetypes=IMAGES)
        if not path:
            return
        self.container.set(path)
        if stego.looks_like_container(path):
            self.verdict.config(text="Вложение найдено.", fg=GREEN)
        else:
            self.verdict.config(
                text="Метки вложения нет. Либо в картинке ничего не спрятано, "
                     "либо её пересохранили в JPEG и данные уничтожены.", fg=ORANGE)

    def _on_extract(self) -> None:
        if self.container.path is None:
            return self._say("Выберите картинку с вложением.", ORANGE)

        out_dir = filedialog.askdirectory(parent=self, title="Куда сохранить файл")
        if not out_dir:
            return

        self._busy(True, "Достаю…")
        threading.Thread(target=self._do_extract, args=(out_dir,), daemon=True).start()

    def _do_extract(self, out_dir: str) -> None:
        try:
            info = stego.extract(self.container.path, out_dir, self.pass2_var.get())
        except stego.StegoError as error:
            self.after(0, self._done_extract, None, str(error))
        except Exception as error:
            self.after(0, self._done_extract, None, f"{type(error).__name__}: {error}")
        else:
            self.after(0, self._done_extract, info, None)

    def _done_extract(self, info: dict | None, error: str | None) -> None:
        self._busy(False)
        if error:
            self._say(error, RED)
            return
        self._say(f"Извлечено: {info['name']} ({stego.human_size(info['size'])})\n"
                  f"{info['path']}", GREEN)

    # ------------------------------------------------------------------

    def _busy(self, active: bool, text: str = "") -> None:
        state = "disabled" if active else "normal"
        self.hide_btn.config(state=state)
        self.extract_btn.config(state=state)
        if active:
            self._say(text, ORANGE)
        self.config(cursor="watch" if active else "")

    def _say(self, text: str, color: str = MUTED) -> None:
        self.status.config(text=text, fg=color)


def main() -> None:
    try:
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
