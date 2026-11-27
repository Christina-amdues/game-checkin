# -*- coding: utf-8 -*-
"""
游戏打卡 —— 毛玻璃主题版

· 背景图铺满整页,列表是一块虚化的玻璃面板,图片从四周和顶部完整露出来
· 每天点一下记录打卡,自动统计「连续 / 最长 / 累计」
· 数据存在程序同目录的 data.json,不联网

双击「启动打卡.bat」运行。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import uuid

import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox

try:
    import winsound
except Exception:  # 非 Windows 或没有 winsound
    winsound = None

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageTk

    HAS_PIL = True
except Exception:  # 没装 Pillow 时退回纯色界面
    HAS_PIL = False


APP_TITLE = "游戏打卡"
FONT = "Microsoft YaHei UI"

C_FALLBACK = "#121722"      # 没有背景图时的底色
C_FALLBACK_CARD = "#eef1f6"
C_TEXT = "#10151c"
C_SUB = "#4b5568"
C_LINE = "#d7dee9"
C_ACCENT = "#2f6feb"
C_ACCENT_DOWN = "#2558c4"
C_DONE = "#18a058"
C_DONE_SOFT = "#e6f7ee"
C_RING = "#2f6feb"
C_ON_PHOTO = "#ffffff"
C_ON_PHOTO_SOFT = "#e2e9f6"

DATA_FILE = "data.json"
SETTINGS_FILE = "settings.json"
APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))

# ---- 版面尺寸(想调大小改这里) --------------------------------------
HEADER_H = 132          # 顶部文字区高度
FOOTER_H = 78           # 底部按钮区高度
CARD_MX = 20            # 玻璃面板左右留白
CARD_RADIUS = 18        # 玻璃面板圆角
CARD_PAD_TOP = 8        # 面板内上边距
CARD_PAD_BOTTOM = 10
ROW_H = 66              # 每行高度
BTN_W = 82              # 打卡按钮宽度
GLASS_BLUR = 15         # 玻璃虚化强度
GLASS_WHITE = 0.54      # 玻璃的白度(0=全透,1=全白)

REMIND_TASK = "游戏打卡每日提醒"   # Windows 计划任务的名字
DEFAULT_REMIND_TIME = "21:00"



# ======================================================================
# 扩展点 —— 背景图
# ======================================================================

BACKGROUND_IMAGE = ""   # 背景图路径,留空则用内置深色渐变;也可以直接在程序里右键更换


def background_source(width, height):
    """扩展点:返回背景图。

    可以返回:
      · 图片文件路径(str)
      · PIL.Image 对象(想自己画渐变、拼图时用)
      · None —— 使用内置的深色渐变

    想换图,改上面的 BACKGROUND_IMAGE 就行;程序里右键也能换(会记住)。
    """
    return BACKGROUND_IMAGE


# ---------------------------------------------------------------- 数据层

def writable_dir() -> str:
    probe = os.path.join(APP_DIR, ".write_probe")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return APP_DIR
    except OSError:
        fallback = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "GameCheckin")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def load_settings(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def save_settings(path: str, data: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_data(path: str) -> dict:
    if not os.path.exists(path):
        return {"version": 1, "games": []}
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        try:
            os.replace(path, path + ".bak")
        except OSError:
            pass
        return {"version": 1, "games": []}

    games = []
    for g in data.get("games", []):
        name = str(g.get("name", "")).strip()
        if not name:
            continue
        records = sorted({d for d in g.get("records", []) if _is_date(d)})
        games.append({"id": g.get("id") or uuid.uuid4().hex, "name": name, "records": records})
    return {"version": 1, "games": games}


def _is_date(text) -> bool:
    try:
        dt.date.fromisoformat(str(text))
        return True
    except (TypeError, ValueError):
        return False


def save_data(path: str, data: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def compute_streak(records, today: dt.date) -> int:
    """从今天(或昨天)往前数连续天数;今天还没打卡时不清零。"""
    s = set(records)
    cur = today
    if cur.isoformat() not in s:
        cur -= dt.timedelta(days=1)
        if cur.isoformat() not in s:
            return 0
    n = 0
    while cur.isoformat() in s:
        n += 1
        cur -= dt.timedelta(days=1)
    return n


def compute_longest(records) -> int:
    days = sorted({dt.date.fromisoformat(r) for r in records})
    if not days:
        return 0
    best = run = 1
    for prev, cur in zip(days, days[1:]):
        run = run + 1 if (cur - prev).days == 1 else 1
        best = max(best, run)
    return best


# ---------------------------------------------------------------- 图像

def _cover_fit(img: "Image.Image", width: int, height: int) -> "Image.Image":
    w0, h0 = img.size
    if not w0 or not h0:
        return Image.new("RGB", (width, height), (18, 23, 34))
    scale = max(width / w0, height / h0)
    img = img.resize((max(1, round(w0 * scale)), max(1, round(h0 * scale))), Image.LANCZOS)
    left = (img.width - width) // 2
    top = (img.height - height) // 2
    return img.crop((left, top, left + width, top + height))


def _gradient(width: int, height: int) -> "Image.Image":
    """没有背景图时用的内置深色渐变。"""
    top, bottom = (26, 36, 62), (11, 14, 26)
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        draw.line(
            [(0, y), (width, y)],
            fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)),
        )
    return img


def _scrims(img: "Image.Image", header_alpha: int, footer_alpha: int) -> "Image.Image":
    """顶部和底部的暗化;强度按图片明暗自适应,暗图压得多、亮图压得少。"""
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    span = HEADER_H + 40
    for y in range(min(h, span)):
        alpha = int(header_alpha * (1 - y / span) ** 1.2)
        draw.line([(0, y), (w, y)], fill=(6, 10, 20, alpha))

    span_b = FOOTER_H + 30
    for i in range(min(h, span_b)):
        y = h - 1 - i
        alpha = int(footer_alpha * (1 - i / span_b) ** 1.4)
        draw.line([(0, y), (w, y)], fill=(6, 10, 20, alpha))

    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def _luma(img: "Image.Image", box) -> int:
    """一块区域的平均亮度,0~255。"""
    small = img.crop(box).convert("L").resize((1, 1), Image.BOX)
    return int(small.getpixel((0, 0)))


def _soften_edges(img: "Image.Image", radius: int = 14) -> "Image.Image":
    """上下两条文字带做虚化(中间保持清晰),字压上去才不会花。"""
    w, h = img.size
    blurred = img.filter(ImageFilter.GaussianBlur(radius))
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)

    bottom_start = h - FOOTER_H
    for y in range(h):
        if y < HEADER_H:
            alpha = int(240 * (1 - y / HEADER_H) ** 0.65)
        elif y >= bottom_start:
            alpha = int(240 * ((y - bottom_start) / max(1, FOOTER_H)) ** 0.65)
        else:
            alpha = 0
        if alpha:
            draw.line([(0, y), (w, y)], fill=alpha)

    return Image.composite(blurred, img, mask)




def _rounded_mask(width: int, height: int, radius: int) -> "Image.Image":
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, width - 1, height - 1], radius=radius, fill=255
    )
    return mask


# ---------------------------------------------------------------- 小部件

def make_app_icon(size: int = 64):
    """蓝底白勾的圆角图标(不依赖图片文件)。"""
    try:
        img = tk.PhotoImage(width=size, height=size)
    except tk.TclError:
        return None

    r = size * 0.22
    lo, hi = size * 0.02, size - size * 0.02
    p1 = (size * 0.27, size * 0.52)
    p2 = (size * 0.44, size * 0.69)
    p3 = (size * 0.74, size * 0.33)
    half = size * 0.055

    def seg_dist(px, py, a, b):
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy or 1.0
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
        cx, cy = ax + t * dx, ay + t * dy
        return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5

    for y in range(size):
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            cx = min(max(px, lo + r), hi - r)
            cy = min(max(py, lo + r), hi - r)
            if ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5 > r:
                continue
            dist = min(seg_dist(px, py, p1, p2), seg_dist(px, py, p2, p3))
            img.put(C_ON_PHOTO if dist <= half else C_ACCENT, (x, y))
    return img


class NameDialog(tk.Toplevel):
    """输入游戏名的模态小窗。"""

    def __init__(self, parent, title: str, prompt: str, initial: str = ""):
        super().__init__(parent)
        self.result = None
        self.title(title)
        self.configure(bg="white")
        self.resizable(False, False)
        self.transient(parent)

        body = tk.Frame(self, bg="white", padx=20, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=prompt, font=(FONT, 10), fg=C_SUB, bg="white").pack(anchor="w")

        self.var = tk.StringVar(value=initial)
        entry = tk.Entry(
            body, textvariable=self.var, font=(FONT, 12), relief="flat",
            bg="#f2f4f7", fg=C_TEXT, insertbackground=C_TEXT,
            highlightthickness=1, highlightbackground=C_LINE, highlightcolor=C_ACCENT,
        )
        entry.pack(fill="x", pady=(8, 16), ipady=6, ipadx=8)
        entry.select_range(0, "end")

        row = tk.Frame(body, bg="white")
        row.pack(fill="x")
        tk.Button(
            row, text="取消", font=(FONT, 10), fg=C_SUB, bg="white",
            activebackground="#eef0f3", activeforeground=C_TEXT,
            relief="flat", bd=0, padx=14, pady=6, cursor="hand2",
            command=self._cancel,
        ).pack(side="right")
        tk.Button(
            row, text="确定", font=(FONT, 10, "bold"), fg="white", bg=C_ACCENT,
            activebackground=C_ACCENT_DOWN, activeforeground="white",
            relief="flat", bd=0, padx=18, pady=6, cursor="hand2",
            command=self._ok,
        ).pack(side="right", padx=(0, 8))

        entry.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self._cancel())
        self.bind("<Return>", lambda e: self._ok())

        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        self.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 3}")

        self.grab_set()
        entry.focus_set()
        self.wait_window(self)

    def _ok(self):
        self.result = self.var.get()
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()


# ---------------------------------------------------------------- 主窗口

class CheckinApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.configure(bg=C_FALLBACK)

        width, height = 560, 680
        x = max(0, (self.winfo_screenwidth() - width) // 2)
        y = max(0, (self.winfo_screenheight() - height) // 2 - 30)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(480, 540)

        self._icon = make_app_icon()
        if self._icon is not None:
            try:
                self.iconphoto(True, self._icon)
            except tk.TclError:
                pass

        self.data_path = os.path.join(writable_dir(), DATA_FILE)
        self.settings_path = os.path.join(os.path.dirname(self.data_path), SETTINGS_FILE)
        self.settings = load_settings(self.settings_path)
        self.data = load_data(self.data_path)
        self.today = dt.date.today()

        # 字体
        self.f_name = tkfont.Font(family=FONT, size=11, weight="bold")
        self.f_sub = tkfont.Font(family=FONT, size=9)
        self.f_btn = tkfont.Font(family=FONT, size=10, weight="bold")
        self.f_title = tkfont.Font(family=FONT, size=11, weight="bold")
        self.f_date = tkfont.Font(family=FONT, size=10)
        self.f_tip = tkfont.Font(family=FONT, size=10)
        self.f_big = tkfont.Font(family=FONT, size=34, weight="bold")
        self.f_slash = tkfont.Font(family=FONT, size=15)
        self.f_hint = tkfont.Font(family=FONT, size=9)
        self.f_empty = tkfont.Font(family=FONT, size=12)
        self.m_big = self.f_big.metrics()

        self._base_cache = None     # (key, base_rgb, glass_rgba, card_box)
        self._img_full = None
        self._img_card = None
        self._resize_job = None
        self._thumb = None

        self._build()
        self.refresh()
        self.after(60, self._on_first_map)
        self.after(30_000, self._heartbeat)
        self.bind("<FocusIn>", self._on_focus)

    # -- 布局

    def _build(self):
        self.bg = tk.Canvas(self, bg=C_FALLBACK, highlightthickness=0, bd=0)
        self.bg.place(x=0, y=0, relwidth=1, relheight=1)
        self._bg_item = self.bg.create_image(0, 0, anchor="nw")

        self.card = tk.Canvas(self, bg=C_FALLBACK_CARD, highlightthickness=0, bd=0)
        self.card.place(
            x=CARD_MX, y=HEADER_H,
            relwidth=1.0, width=-2 * CARD_MX,
            relheight=1.0, height=-(HEADER_H + FOOTER_H),
        )
        self._card_bg = self.card.create_image(0, 0, anchor="nw", tags="bg")
        self.card.configure(yscrollincrement=1, yscrollcommand=self._on_card_scroll)

        self.bind("<Configure>", self._on_resize)
        self.bind_all("<MouseWheel>", self._on_wheel)

        self.bg.bind("<Button-3>", self._bg_menu)
        self.card.bind("<Button-3>", self._card_menu)
        self.card.bind("<Button-1>", self._card_click)
        self.card.bind("<Double-Button-1>", self._card_double)

    def _on_first_map(self):
        self._compose()
        self.refresh()

    # -- 背景合成

    def _source_image(self, width, height):
        raw = self.settings.get("background") or background_source(width, height)
        if isinstance(raw, Image.Image):
            return _cover_fit(raw.convert("RGB"), width, height)
        if isinstance(raw, str) and raw.strip() and os.path.exists(raw):
            try:
                with Image.open(raw) as im:
                    return _cover_fit(im.convert("RGB"), width, height)
            except Exception:
                return None
        return None

    def _ensure_base(self, width, height):
        """算出(底图, 玻璃面板, 面板位置),尺寸或图片没变就复用。"""
        raw = self.settings.get("background") or background_source(width, height)
        key = (width, height, str(raw))
        if self._base_cache and self._base_cache[0] == key:
            return self._base_cache[1:]

        base = self._source_image(width, height) if HAS_PIL else None
        if base is None:
            base = _gradient(width, height) if HAS_PIL else None
        if base is None:
            self._base_cache = None
            return None

        # 上下两条文字带虚化,中间保持清晰
        base = _soften_edges(base)

        # 先量亮度,再决定压暗多少、字用什么颜色
        header_lum = _luma(base, (0, 0, width, HEADER_H))
        footer_lum = _luma(base, (0, height - FOOTER_H, width, height))
        self._bright = {
            "header": header_lum >= 150,
            "footer": footer_lum >= 150,
        }
        base = _scrims(
            base,
            header_alpha=55 if self._bright["header"] else 190,
            footer_alpha=50 if self._bright["footer"] else 160,
        )

        cx, cy = CARD_MX, HEADER_H
        cw = max(8, width - 2 * CARD_MX)
        ch = max(8, height - HEADER_H - FOOTER_H)

        glass = base.crop((cx, cy, cx + cw, cy + ch))
        glass = glass.filter(ImageFilter.GaussianBlur(GLASS_BLUR))
        glass = Image.blend(glass, Image.new("RGB", glass.size, (255, 255, 255)), GLASS_WHITE)
        glass = glass.convert("RGBA")
        glass.putalpha(_rounded_mask(cw, ch, CARD_RADIUS))

        self._base_cache = (key, base, glass, (cx, cy, cw, ch))
        return base, glass, (cx, cy, cw, ch)

    def _draw_progress(self, img, done, total):
        """把进度条直接画进底图(画布控件做不出半透明)。"""
        w = img.width
        top, height, radius = HEADER_H - 34, 4, 2
        x1, x2 = 24, 224
        if x2 <= x1 + 8:
            return img
        bright = getattr(self, "_bright", {}).get("header", False)
        track = (0, 0, 0, 40) if bright else (255, 255, 255, 46)
        if bright:
            fill = (24, 160, 88, 235) if done == total and total else (47, 111, 235, 235)
        else:
            fill = (110, 214, 156, 220) if done == total and total else (255, 255, 255, 205)

        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        draw.rounded_rectangle([x1, top, x2, top + height], radius=radius, fill=track)
        if total:
            ratio = done / total
            if ratio > 0:
                fill_w = max(height, int((x2 - x1) * ratio))
                draw.rounded_rectangle([x1, top, x1 + fill_w, top + height], radius=radius, fill=fill)
        return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    def _compose(self):
        if not HAS_PIL:
            return
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        prepared = self._ensure_base(width, height)
        if prepared is None:
            return
        base, glass, (cx, cy, cw, ch) = prepared

        done = sum(1 for g in self.games if self.today.isoformat() in g["records"])
        img = base.copy()
        img.paste(glass, (cx, cy), glass)
        img = self._draw_progress(img, done, len(self.games))

        self._img_full = ImageTk.PhotoImage(img)
        self._img_card = ImageTk.PhotoImage(img.crop((cx, cy, cx + cw, cy + ch)))
        self.bg.itemconfigure(self._bg_item, image=self._img_full)
        self.card.itemconfigure(self._card_bg, image=self._img_card)
        self.bg.configure(bg=C_FALLBACK)
        self.card.configure(bg=C_FALLBACK_CARD)

    # -- 事件

    def _on_resize(self, event):
        if event.widget is not self:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = self.after(180, self._after_resize)

    def _after_resize(self):
        self._resize_job = None
        self._base_cache = None
        self._compose()
        self.refresh()

    def _on_wheel(self, event):
        widget = self.winfo_containing(event.x_root, event.y_root)
        while widget is not None:
            if widget is self.card:
                self.card.yview_scroll(int(-event.delta / 120) * 34, "units")
                return
            widget = getattr(widget, "master", None)

    def _on_card_scroll(self, first, last):
        if self._img_card is not None:
            self.card.coords(self._card_bg, 0, self.card.canvasy(0))
        self._draw_thumb(float(first), float(last))

    def _draw_thumb(self, first, last):
        cw = max(1, self.card.winfo_width())
        ch = max(1, self.card.winfo_height())
        if last - first >= 0.999:
            if self._thumb is not None:
                self.card.delete("thumb")
                self._thumb = None
            return
        y0 = int(first * ch) + 6
        y1 = int(last * ch) - 6
        if y1 - y0 < 20:
            y1 = y0 + 20
        if self._thumb is None:
            self._thumb = self.card.create_oval(
                cw - 9, y0, cw - 5, y1, fill="#8fa1bb", outline="", tags="thumb"
            )
        else:
            self.card.coords(self._thumb, cw - 9, y0, cw - 5, y1)

    # -- 刷新

    @property
    def games(self) -> list:
        return self.data["games"]

    def refresh(self):
        if self.winfo_width() <= 1:
            return
        self._compose()
        self._render_header()
        self._render_footer()
        self._render_rows()

    def _text(self, x, y, text, font, fill, anchor="nw", shadow=None, tags="ui"):
        """在底图上写字;带一层 1px 投影,亮图暗图都压得住。"""
        if shadow:
            self.bg.create_text(
                x + 1, y + 1, text=text, font=font, fill=shadow, anchor=anchor, tags=tags
            )
        return self.bg.create_text(
            x, y, text=text, font=font, fill=fill, anchor=anchor, tags=tags
        )

    def _render_header(self):
        self.bg.delete("ui")
        width = max(1, self.winfo_width())
        bright = getattr(self, "_bright", {}).get("header", False)
        fg = C_TEXT if bright else C_ON_PHOTO
        fg_soft = C_SUB if bright else C_ON_PHOTO_SOFT
        shadow = "#ffffff" if bright else "#0a0f18"

        self._text(24, 18, "今日打卡", self.f_title, fg, shadow=shadow)
        week = "一二三四五六日"[self.today.weekday()]
        self._text(
            width - 24, 20,
            f"{self.today.year}年{self.today.month}月{self.today.day}日  周{week}",
            self.f_date, fg_soft, anchor="ne", shadow=shadow,
        )

        total = len(self.games)
        done = sum(1 for g in self.games if self.today.isoformat() in g["records"])
        all_done = total > 0 and done == total
        if bright:
            number_color = C_DONE if all_done else C_TEXT
        else:
            number_color = "#8ef0b6" if all_done else C_ON_PHOTO

        self._text(22, 38, str(done), self.f_big, number_color, shadow=shadow)
        big_w = self.f_big.measure(str(done))
        baseline = 38 + self.m_big["ascent"]
        self._text(
            22 + big_w + 6, baseline, f"/ {total}",
            self.f_slash, fg_soft, anchor="sw", shadow=shadow,
        )

        if total == 0:
            tip = "先添加一个游戏"
        elif all_done:
            tip = "今天全部完成 🎉"
        else:
            tip = f"还差 {total - done} 个就齐了"
        self._text(
            width - 24, baseline, tip, self.f_tip, fg_soft, anchor="se", shadow=shadow,
        )


    def _render_footer(self):
        self.bg.delete("foot")
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        bright = getattr(self, "_bright", {}).get("footer", False)

        x1, y1 = 24, height - FOOTER_H + 20
        x2, y2 = x1 + 126, y1 + 38
        chip = "#ffffff"
        text_color = C_ACCENT
        if bright:
            chip = "#ffffff"
        self.bg.create_polygon(
            *self._round_points(x1, y1, x2, y2, 10),
            smooth=True, splinesteps=24, fill=chip, outline="", tags=("foot", "addbtn"),
        )
        self.bg.create_text(
            (x1 + x2) / 2, (y1 + y2) / 2, text="＋  添加游戏",
            font=self.f_btn, fill=text_color, tags=("foot", "addbtn"),
        )
        self.bg.tag_bind("addbtn", "<Button-1>", lambda e: self.add_game())
        self.bg.tag_bind("addbtn", "<Enter>", lambda e: self.bg.configure(cursor="hand2"))
        self.bg.tag_bind("addbtn", "<Leave>", lambda e: self.bg.configure(cursor=""))

        # 提醒设置入口(顶部/侧边找不到的话,这个按钮一直都在)
        rx1, ry1 = x2 + 10, y1
        rx2, ry2 = rx1 + 132, y2
        remind_on = bool(self.settings.get("remind_enabled"))
        remind_time = self.settings.get("remind_time", DEFAULT_REMIND_TIME)
        label = f"⏰ 提醒 {remind_time}" if remind_on else "⏰ 提醒未开"
        self.bg.create_polygon(
            *self._round_points(rx1, ry1, rx2, ry2, 10),
            smooth=True, splinesteps=24, fill="#ffffff", outline="",
            tags=("foot", "remindbtn"),
        )
        self.bg.create_text(
            (rx1 + rx2) / 2, (ry1 + ry2) / 2, text=label,
            font=(FONT, 9), fill=C_TEXT if remind_on else C_SUB,
            tags=("foot", "remindbtn"),
        )
        self.bg.tag_bind("remindbtn", "<Button-1>", lambda e: self.remind_settings())
        self.bg.tag_bind("remindbtn", "<Enter>", lambda e: self.bg.configure(cursor="hand2"))
        self.bg.tag_bind("remindbtn", "<Leave>", lambda e: self.bg.configure(cursor=""))

        self._text(
            width - 24, (y1 + y2) / 2, "双击一行打卡 · 右键换背景图",
            self.f_hint, C_SUB if bright else "#eef3fb",
            anchor="e", shadow="#ffffff" if bright else "#0a0f18", tags="foot",
        )

    def _render_rows(self):
        self.card.delete("row")
        self._thumb = None
        self.card.delete("thumb")

        width = max(1, self.card.winfo_width())
        height = max(1, self.card.winfo_height())
        n = len(self.games)

        if n == 0:
            self.card.create_text(
                width / 2, height / 2 - 18, text="还没有添加游戏", tags="row",
                font=self.f_empty, fill=C_SUB,
            )
            self.card.create_text(
                width / 2, height / 2 + 8, text="点下面「添加游戏」加一个", tags="row",
                font=self.f_sub, fill=C_SUB,
            )
            self.card.configure(scrollregion=(0, 0, width, height))
            return

        today_s = self.today.isoformat()
        for i, game in enumerate(self.games):
            top = CARD_PAD_TOP + i * ROW_H
            records = game["records"]
            checked = today_s in records

            self.card.create_text(
                18, top + 12, text=game["name"], anchor="nw", tags="row",
                font=self.f_name, fill=C_TEXT,
            )
            if records:
                sub = (
                    f"连续 {compute_streak(records, self.today)} 天"
                    f"  ·  最长 {compute_longest(records)} 天"
                    f"  ·  累计 {len(records)} 天"
                )
            else:
                sub = "还没有打卡记录,点右边开个头"
            self.card.create_text(
                18, top + 35, text=sub, anchor="nw", tags="row",
                font=self.f_sub, fill=C_SUB,
            )

            self._draw_dots(top, records, width)

            bx2 = width - 18
            bx1 = bx2 - BTN_W
            box = self._round_points(bx1, top + 16, bx2, top + 50, 8)
            self.card.create_polygon(
                *box, smooth=True, splinesteps=20, tags="row",
                fill=C_DONE_SOFT if checked else C_ACCENT, outline="",
            )
            self.card.create_text(
                (bx1 + bx2) / 2, top + 33, anchor="center", tags="row",
                text="✓ 已打卡" if checked else "打 卡",
                font=self.f_btn, fill=C_DONE if checked else "#ffffff",
            )

            if i < n - 1:
                self.card.create_line(
                    18, top + ROW_H - 1, width - 18, top + ROW_H - 1,
                    fill=C_LINE, tags="row",
                )

        content = CARD_PAD_TOP + n * ROW_H + CARD_PAD_BOTTOM
        self.card.configure(scrollregion=(0, 0, width, max(content, height)))
        first, last = self.card.yview()
        self._draw_thumb(first, last)

    def _draw_dots(self, top: int, records, width: int):
        filled = set(records)
        span = 7 * 16
        start = width - 18 - BTN_W - 14 - span
        cy = top + 33
        for k in range(7):
            day = self.today - dt.timedelta(days=6 - k)
            cx = start + k * 16 + 8
            if day == self.today:
                self.card.create_oval(
                    cx - 8, cy - 8, cx + 8, cy + 8,
                    outline=C_RING, width=1, tags="row",
                )
            if day.isoformat() in filled:
                color = C_DONE if day == self.today else C_ACCENT
                self.card.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill=color, outline="", tags="row")
            else:
                self.card.create_oval(
                    cx - 5, cy - 5, cx + 5, cy + 5,
                    fill="#ffffff", outline="#c3cede", width=1, tags="row",
                )

    # -- 命中判断

    def _row_index(self, doc_y: float):
        if doc_y < CARD_PAD_TOP:
            return None
        idx = int((doc_y - CARD_PAD_TOP) // ROW_H)
        if 0 <= idx < len(self.games):
            return idx
        return None

    def _in_button(self, x: float) -> bool:
        width = self.card.winfo_width()
        return width - 18 - BTN_W <= x <= width - 18

    def _card_click(self, event):
        idx = self._row_index(self.card.canvasy(event.y))
        if idx is None or not self._in_button(event.x):
            return
        self.toggle(self.games[idx])

    def _card_double(self, event):
        idx = self._row_index(self.card.canvasy(event.y))
        if idx is not None:
            self.toggle(self.games[idx])

    # -- 菜单

    def _card_menu(self, event):
        idx = self._row_index(self.card.canvasy(event.y))
        menu = tk.Menu(self, tearoff=0, font=(FONT, 10))
        if idx is None:
            self._fill_bg_menu(menu)
        else:
            game = self.games[idx]
            menu.add_command(label="重命名", command=lambda: self.rename(game))
            menu.add_command(label=f"删除「{game['name']}」", command=lambda: self.delete(game))
            menu.add_separator()
            self._fill_bg_menu(menu)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _bg_menu(self, event):
        menu = tk.Menu(self, tearoff=0, font=(FONT, 10))
        self._fill_bg_menu(menu)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _fill_bg_menu(self, menu):
        menu.add_command(label="更换背景图…", command=self.choose_background)
        if self.settings.get("background"):
            menu.add_command(label="恢复默认背景", command=self.reset_background)
        menu.add_separator()
        menu.add_command(label="提醒设置…", command=self.remind_settings)

    def remind_settings(self):
        dlg = tk.Toplevel(self)
        dlg.title("提醒设置")
        dlg.configure(bg="white")
        dlg.resizable(False, False)
        dlg.transient(self)

        body = tk.Frame(dlg, bg="white", padx=22, pady=18)
        body.pack(fill="both", expand=True)

        var_on = tk.BooleanVar(value=bool(self.settings.get("remind_enabled")))
        var_time = tk.StringVar(value=self.settings.get("remind_time", DEFAULT_REMIND_TIME))

        tk.Checkbutton(
            body, text="每天提醒我一次", variable=var_on, bg="white", fg=C_TEXT,
            activebackground="white", font=(FONT, 10), anchor="w", cursor="hand2",
        ).pack(anchor="w")

        row = tk.Frame(body, bg="white")
        row.pack(anchor="w", pady=(10, 0))
        tk.Label(row, text="时间", font=(FONT, 10), fg=C_SUB, bg="white").pack(side="left")
        tk.Entry(
            row, textvariable=var_time, width=7, font=(FONT, 11), relief="flat",
            bg="#f2f4f7", fg=C_TEXT, justify="center",
            highlightthickness=1, highlightbackground=C_LINE, highlightcolor=C_ACCENT,
        ).pack(side="left", padx=(8, 6), ipady=4)
        tk.Label(row, text="(24 小时制,如 21:00)", font=(FONT, 9), fg=C_SUB, bg="white").pack(side="left")

        tk.Label(
            body,
            text="到点如果还有游戏没打卡,会弹窗提醒;全部打完了就不打扰。\n"
                 "程序没开着也会提醒(靠 Windows 计划任务)。",
            font=(FONT, 9), fg=C_SUB, bg="white", justify="left", wraplength=330,
        ).pack(anchor="w", pady=(12, 0))

        row2 = tk.Frame(body, bg="white")
        row2.pack(fill="x", pady=(16, 0))

        def save():
            raw = var_time.get()
            parsed = parse_hhmm(raw)
            enabled = var_on.get()
            if enabled and not parsed:
                messagebox.showwarning("时间格式不对", "请按 21:00 这样填(24 小时制)。", parent=dlg)
                return
            # 先把计划任务弄好,成功了再写配置;否则配置和任务会对不上
            ok, msg = install_daily_task(parsed) if (enabled and parsed) else remove_daily_task()
            if ok:
                self.settings["remind_enabled"] = enabled
                self.settings["remind_time"] = parsed or DEFAULT_REMIND_TIME
                self._save_settings()
            dlg.destroy()
            self.refresh()
            if ok:
                messagebox.showinfo("提醒设置", msg, parent=self)
            else:
                messagebox.showerror("提醒设置失败", msg, parent=self)

        def try_now():
            try:
                subprocess.Popen(
                    app_command() + ["--remind"], cwd=APP_DIR,
                    creationflags=0x08000000, close_fds=True,
                )
            except OSError:
                pass

        tk.Button(
            row2, text="试一下", font=(FONT, 9), fg=C_SUB, bg="white",
            activebackground="#eef0f3", relief="flat", bd=0, padx=10, pady=6,
            cursor="hand2", command=try_now,
        ).pack(side="left")
        tk.Button(
            row2, text="保存", font=(FONT, 10, "bold"), fg="white", bg=C_ACCENT,
            activebackground=C_ACCENT_DOWN, activeforeground="white",
            relief="flat", bd=0, padx=18, pady=6, cursor="hand2", command=save,
        ).pack(side="right")
        tk.Button(
            row2, text="取消", font=(FONT, 10), fg=C_SUB, bg="white",
            activebackground="#eef0f3", activeforeground=C_TEXT,
            relief="flat", bd=0, padx=14, pady=6, cursor="hand2", command=dlg.destroy,
        ).pack(side="right", padx=(0, 8))

        dlg.update_idletasks()
        w, h = dlg.winfo_width(), dlg.winfo_height()
        px, py = self.winfo_rootx(), self.winfo_rooty()
        pw, ph = self.winfo_width(), self.winfo_height()
        dlg.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 3}")
        dlg.grab_set()
        dlg.wait_window(dlg)

    def choose_background(self):
        path = filedialog.askopenfilename(
            parent=self, title="选择背景图",
            filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.bmp"), ("所有文件", "*.*")],
        )
        if not path:
            return
        self.settings["background"] = path
        self._save_settings()
        self._base_cache = None
        self.refresh()

    def reset_background(self):
        self.settings.pop("background", None)
        self._save_settings()
        self._base_cache = None
        self.refresh()

    def _save_settings(self):
        try:
            save_settings(self.settings_path, self.settings)
        except OSError as exc:
            messagebox.showerror("保存失败", f"偏好没能写进磁盘:\n{exc}", parent=self)

    # -- 操作

    def toggle(self, game: dict):
        today_s = self.today.isoformat()
        if today_s in game["records"]:
            if not messagebox.askyesno(
                "取消打卡",
                f"确定取消「{game['name']}」今天的打卡吗?\n连续天数会相应减少。",
                parent=self,
            ):
                return
            game["records"].remove(today_s)
        else:
            game["records"].append(today_s)
            game["records"].sort()
        self._save()
        self.refresh()

    def add_game(self):
        names = {g["name"] for g in self.games}
        while True:
            dlg = NameDialog(self, "添加游戏", "游戏名称")
            if dlg.result is None:
                return
            name = dlg.result.strip()
            if not name:
                return
            if name in names:
                messagebox.showwarning("名字重复了", f"已经有一个叫「{name}」的游戏。", parent=self)
                continue
            break
        self.games.append({"id": uuid.uuid4().hex, "name": name, "records": []})
        self._save()
        self.refresh()

    def rename(self, game: dict):
        names = {g["name"] for g in self.games if g is not game}
        while True:
            dlg = NameDialog(self, "重命名", "新的游戏名称", game["name"])
            if dlg.result is None:
                return
            name = dlg.result.strip()
            if not name:
                return
            if name in names:
                messagebox.showwarning("名字重复了", f"已经有一个叫「{name}」的游戏。", parent=self)
                continue
            break
        game["name"] = name
        self._save()
        self.refresh()

    def delete(self, game: dict):
        ok = messagebox.askyesno(
            "删除游戏",
            f"确定删除「{game['name']}」吗?\n它的 {len(game['records'])} 条打卡记录会一起删掉,无法恢复。",
            parent=self,
        )
        if not ok:
            return
        self.games.remove(game)
        self._save()
        self.refresh()

    # -- 存储与时钟

    def _save(self):
        try:
            save_data(self.data_path, self.data)
        except OSError as exc:
            messagebox.showerror("保存失败", f"数据没能写进磁盘:\n{exc}", parent=self)

    def _heartbeat(self):
        if dt.date.today() != self.today:
            self.today = dt.date.today()
            self.refresh()
        self.after(30_000, self._heartbeat)

    def _on_focus(self, _event=None):
        if dt.date.today() != self.today:
            self.today = dt.date.today()
            self.refresh()

    @staticmethod
    def _round_points(x1, y1, x2, y2, r):
        return [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]

    def report_callback_exception(self, exc, val, tb):
        import traceback

        detail = "".join(traceback.format_exception(exc, val, tb))
        try:
            with open(os.path.join(os.path.dirname(self.data_path), "error.log"), "a", encoding="utf-8") as f:
                f.write(dt.datetime.now().isoformat(timespec="seconds") + "\n" + detail + "\n")
        except OSError:
            pass
        try:
            messagebox.showerror(
                "出错了", f"程序遇到了一个错误:\n\n{val}\n\n详情已写入 error.log。", parent=self
            )
        except tk.TclError:
            pass


# ======================================================================
# 每日提醒:--remind 模式 + Windows 计划任务
# ======================================================================

def _pythonw_path() -> str:
    candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return candidate if os.path.exists(candidate) else sys.executable


def app_command() -> list:
    """打开主程序的命令行。"""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [_pythonw_path(), os.path.join(APP_DIR, "game_checkin.pyw")]


def reminder_command() -> str:
    """计划任务里要执行的命令行(带 --remind)。"""
    return " ".join(f'"{p}"' for p in app_command() + ["--remind"])


def _run_hidden(args) -> tuple:
    """跑一个隐藏窗口的命令,返回 (成功?, 输出)。"""
    try:
        proc = subprocess.run(args, capture_output=True, creationflags=0x08000000)
    except OSError as exc:
        return False, str(exc)
    raw = (proc.stdout or b"") + (proc.stderr or b"")
    for enc in ("utf-8", "gbk"):
        try:
            return proc.returncode == 0, raw.decode(enc).strip()
        except UnicodeDecodeError:
            continue
    return proc.returncode == 0, raw.decode("gbk", errors="ignore").strip()


def _ps(script: str) -> tuple:
    return _run_hidden([
        "powershell", "-NoProfile", "-NonInteractive",
        "-ExecutionPolicy", "Bypass", "-Command", script,
    ])


def _task_action() -> tuple:
    """计划任务要做的事:返回 (可执行文件, 参数)。"""
    if getattr(sys, "frozen", False):
        return sys.executable, "--remind"
    script = os.path.join(APP_DIR, "game_checkin.pyw")
    return _pythonw_path(), f'"{script}" --remind'


def task_installed() -> bool:
    ok, text = _ps(
        f"if (Get-ScheduledTask -TaskName '{REMIND_TASK}' -ErrorAction SilentlyContinue) "
        "{ 'YES' } else { 'NO' }"
    )
    return ok and "YES" in text


def install_daily_task(time_str: str) -> tuple:
    if not time_str:
        return False, "时间格式不对,应该像 21:00 这样"
    exe, args = _task_action()
    ok_text = f"已设置:每天 {time_str} 检查一次,还没打完就弹窗"

    # 首选 PowerShell 的 ScheduledTasks 模块:路径是当参数传的,不会被引号/路径规则搞坏
    script = (
        "$ErrorActionPreference='Stop';"
        f"$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '{args}';"
        f"$t = New-ScheduledTaskTrigger -Daily -At '{time_str}';"
        f"Register-ScheduledTask -TaskName '{REMIND_TASK}' -Action $a -Trigger $t -Force | Out-Null;"
        "Write-Output 'DONE'"
    )
    ok, text = _ps(script)
    if ok and "DONE" in text:
        return True, ok_text

    # 退路:schtasks
    ok2, text2 = _run_hidden([
        "schtasks", "/Create", "/F", "/TN", REMIND_TASK,
        "/TR", reminder_command(), "/SC", "DAILY", "/ST", time_str,
    ])
    if ok2:
        return True, ok_text
    return False, (text2 or text or "创建计划任务失败")


def remove_daily_task() -> tuple:
    ok, _ = _ps(
        f"Unregister-ScheduledTask -TaskName '{REMIND_TASK}' -Confirm:$false -ErrorAction Stop;"
        "Write-Output 'DONE'"
    )
    if ok:
        return True, "已关闭每日提醒"
    ok2, _ = _run_hidden(["schtasks", "/Delete", "/F", "/TN", REMIND_TASK])
    if ok2:
        return True, "已关闭每日提醒"
    return True, "提醒本来就没开"


def parse_hhmm(text):
    """把 "9:5" "09:05" "21:00" 统一成 HH:MM。"""
    m = re.fullmatch(r"\s*(\d{1,2})[:：](\d{1,2})\s*", text or "")
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    if 0 <= hour < 24 and 0 <= minute < 60:
        return f"{hour:02d}:{minute:02d}"
    return None


def run_reminder():
    """--remind 模式:今天有没打完的就弹提醒,全打完就静默退出。"""
    data_path = os.path.join(writable_dir(), DATA_FILE)
    settings = load_settings(os.path.join(os.path.dirname(data_path), SETTINGS_FILE))
    if not settings.get("remind_enabled", True):
        return
    data = load_data(data_path)
    games = data.get("games", [])
    today = dt.date.today()
    pending = [g for g in games if today.isoformat() not in g.get("records", [])]
    if not pending:
        return
    ReminderWindow(pending, games).mainloop()


class ReminderWindow(tk.Tk):
    """提醒小窗:置顶、带提示音,列出还没打卡的游戏。"""

    def __init__(self, pending, games):
        super().__init__()
        self.title("游戏打卡 · 今日提醒")
        width, height = 420, 210
        x = max(0, (self.winfo_screenwidth() - width) // 2)
        y = max(0, (self.winfo_screenheight() - height) // 2 - 90)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.resizable(False, False)
        self.configure(bg="white")
        self.attributes("-topmost", True)

        icon = make_app_icon()
        if icon is not None:
            self._icon = icon
            try:
                self.iconphoto(True, icon)
            except tk.TclError:
                pass

        body = tk.Frame(self, bg="white", padx=22, pady=18)
        body.pack(fill="both", expand=True)

        done = len(games) - len(pending)
        tk.Label(
            body, text="今天还没打完卡", font=(FONT, 14, "bold"),
            fg=C_TEXT, bg="white", anchor="w",
        ).pack(anchor="w")
        tk.Label(
            body, text=f"已完成 {done} / {len(games)} 个,还剩 {len(pending)} 个",
            font=(FONT, 9), fg=C_SUB, bg="white", anchor="w",
        ).pack(anchor="w", pady=(2, 10))

        names = "、".join(g["name"] for g in pending[:4])
        if len(pending) > 4:
            names += f" 等 {len(pending)} 个"
        tk.Label(
            body, text=names, font=(FONT, 10), fg=C_TEXT, bg="white",
            anchor="w", justify="left", wraplength=370,
        ).pack(anchor="w")

        row = tk.Frame(body, bg="white")
        row.pack(side="bottom", fill="x")
        tk.Button(
            row, text="去打卡", font=(FONT, 10, "bold"), fg="white", bg=C_ACCENT,
            activebackground=C_ACCENT_DOWN, activeforeground="white",
            relief="flat", bd=0, padx=20, pady=7, cursor="hand2",
            command=self._open_app,
        ).pack(side="right")
        tk.Button(
            row, text="知道了", font=(FONT, 10), fg=C_SUB, bg="white",
            activebackground="#eef0f3", activeforeground=C_TEXT,
            relief="flat", bd=0, padx=14, pady=7, cursor="hand2",
            command=self.destroy,
        ).pack(side="right", padx=(0, 8))

        self.after(120, self._alert)
        self.after(1200, lambda: self.attributes("-topmost", True))

    def _alert(self):
        try:
            self.bell()
        except tk.TclError:
            pass
        if winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass
        self.lift()

    def _open_app(self):
        try:
            subprocess.Popen(
                app_command(), cwd=APP_DIR, creationflags=0x08000000, close_fds=True
            )
        except OSError:
            pass
        self.destroy()


def main():
    if "--remind" in sys.argv[1:]:
        try:
            run_reminder()
        except Exception:
            import traceback

            try:
                with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as f:
                    f.write(dt.datetime.now().isoformat(timespec="seconds") + " [remind]\n")
                    f.write(traceback.format_exc() + "\n")
            except OSError:
                pass
        return
    try:
        app = CheckinApp()
        app.mainloop()
    except Exception:
        import traceback

        detail = traceback.format_exc()
        try:
            with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as f:
                f.write(dt.datetime.now().isoformat(timespec="seconds") + "\n" + detail + "\n")
        except OSError:
            pass
        raise


if __name__ == "__main__":
    main()
