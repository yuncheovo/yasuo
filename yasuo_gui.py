import zipfile
import os
import sys
import errno
import queue
from pathlib import Path
from typing import Optional
import tkinter as tk
from tkinter import ttk, filedialog
import threading

from yasuo import compute_batch_sizes, MIN_FILES_PER_ZIP, MAX_FILES_PER_ZIP, DEFAULT_FILES_PER_ZIP


def _resolve_app_dir() -> Path:
    """开发环境用脚本目录；PyInstaller 打包后用解压目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


APP_DIR = _resolve_app_dir()
ASSETS_DIR = APP_DIR / "assets"
HEADER_LOGO_SIZE = 48


def ensure_logo_assets() -> None:
    """将宽图裁成正方形并生成界面用的小图标，避免拉伸变形。"""
    if getattr(sys, "frozen", False):
        return
    src = ASSETS_DIR / "logo.png"
    header = ASSETS_DIR / "logo_header.png"
    if not src.exists():
        return
    if header.exists() and header.stat().st_mtime >= src.stat().st_mtime:
        return
    try:
        from PIL import Image
    except ImportError:
        return
    img = Image.open(src).convert("RGBA")
    w, h = img.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    square = img.crop((left, top, left + side, top + side))
    square.resize(
        (HEADER_LOGO_SIZE, HEADER_LOGO_SIZE), Image.Resampling.LANCZOS
    ).save(header, format="PNG", optimize=True)
    square.resize((256, 256), Image.Resampling.LANCZOS).save(
        ASSETS_DIR / "logo.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def is_writable_dir(path: Path) -> tuple[bool, str]:
    """检查目录是否可写；不存在则尝试创建。"""
    path = Path(path)
    try:
        if path.exists():
            if not path.is_dir():
                return False, "该路径已存在但不是文件夹"
        else:
            path.mkdir(parents=True, exist_ok=True)
        test_file = path / ".write_test_yasuo.tmp"
        test_file.write_text("ok", encoding="utf-8")
        test_file.unlink(missing_ok=True)
        return True, ""
    except PermissionError:
        return False, "没有写入权限"
    except OSError as e:
        if getattr(e, "errno", None) in (errno.EACCES, errno.EPERM, 13):
            return False, "没有写入权限"
        return False, str(e)
    except Exception as e:
        return False, str(e)


class StyledMessageBox:
    """与应用主题一致的美化提示框（替代系统 messagebox）。"""

    STYLES = {
        "info": ("✓", "#10b981", "#ecfdf5"),
        "success": ("✓", "#10b981", "#ecfdf5"),
        "warning": ("!", "#f59e0b", "#fffbeb"),
        "error": ("✕", "#ef4444", "#fef2f2"),
        "question": ("?", "#5b6cf2", "#eef0ff"),
    }

    @classmethod
    def show(
        cls,
        parent: tk.Tk,
        colors: dict,
        kind: str,
        title: str,
        message: str,
        buttons: str = "ok",
    ) -> Optional[bool]:
        """
        buttons: 'ok' | 'yesno'
        返回 True=确定/是, False=否, None=仅关闭（ok）
        """
        symbol, accent, icon_bg = cls.STYLES.get(kind, cls.STYLES["info"])
        result = {"value": None}

        dlg = tk.Toplevel(parent)
        dlg.withdraw()
        dlg.title(title)
        dlg.configure(bg=colors["bg"])
        dlg.resizable(False, False)
        dlg.transient(parent)
        dlg.grab_set()

        ico = ASSETS_DIR / "logo.ico"
        if ico.exists():
            try:
                dlg.iconbitmap(str(ico))
            except tk.TclError:
                pass

        shell = tk.Frame(
            dlg,
            bg=colors["card"],
            highlightbackground=colors["border"],
            highlightthickness=1,
        )
        shell.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        header = tk.Frame(shell, bg=colors["accent"], height=44)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(
            header,
            text=title,
            font=("Microsoft YaHei UI", 11, "bold"),
            fg=colors["header_fg"],
            bg=colors["accent"],
        ).pack(side=tk.LEFT, padx=16, pady=10)

        body = tk.Frame(shell, bg=colors["card"], padx=20, pady=18)
        body.pack(fill=tk.BOTH, expand=True)

        content = tk.Frame(body, bg=colors["card"])
        content.pack(fill=tk.X)

        icon_wrap = tk.Frame(content, bg=icon_bg, width=44, height=44)
        icon_wrap.pack(side=tk.LEFT, padx=(0, 14))
        icon_wrap.pack_propagate(False)
        tk.Label(
            icon_wrap,
            text=symbol,
            font=("Microsoft YaHei UI", 16, "bold"),
            fg=accent,
            bg=icon_bg,
        ).place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            content,
            text=message,
            font=("Microsoft YaHei UI", 10),
            fg=colors["text"],
            bg=colors["card"],
            justify=tk.LEFT,
            wraplength=300,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        btn_bar = tk.Frame(shell, bg=colors["card"], padx=16, pady=12)
        btn_bar.pack(fill=tk.X)

        def _release_grab():
            try:
                dlg.grab_release()
            except tk.TclError:
                pass
            try:
                parent.grab_release()
            except tk.TclError:
                pass

        def close_ok():
            result["value"] = True
            _release_grab()
            dlg.destroy()

        def close_no():
            result["value"] = False
            _release_grab()
            dlg.destroy()

        def make_btn(text, primary, cmd):
            return tk.Button(
                btn_bar,
                text=text,
                font=("Microsoft YaHei UI", 10, "bold" if primary else "normal"),
                fg="#ffffff" if primary else colors["text"],
                bg=colors["accent"] if primary else colors["input_bg"],
                activeforeground="#ffffff" if primary else colors["text"],
                activebackground=colors["accent_hover"] if primary else colors["border"],
                relief="flat",
                cursor="hand2",
                padx=18,
                pady=6,
                command=cmd,
            )

        if buttons == "yesno":
            make_btn("取消", False, close_no).pack(side=tk.RIGHT, padx=(8, 0))
            primary = make_btn("确定", True, close_ok)
            primary.pack(side=tk.RIGHT)
            dlg.bind("<Escape>", lambda _e: close_no())
            primary.focus_set()
        else:
            primary = make_btn("确定", True, close_ok)
            primary.pack(side=tk.RIGHT)
            dlg.bind("<Escape>", lambda _e: close_ok())
            dlg.bind("<Return>", lambda _e: close_ok())
            primary.focus_set()

        dlg.protocol("WM_DELETE_WINDOW", close_ok if buttons == "ok" else close_no)
        dlg.update_idletasks()

        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        dw, dh = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        x = px + max(0, (pw - dw) // 2)
        y = py + max(0, (ph - dh) // 2)
        dlg.geometry(f"+{x}+{y}")

        dlg.deiconify()
        parent.wait_window(dlg)
        return result["value"]


class CompressApp:
    FONT = ("Microsoft YaHei UI", 10)
    FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")
    FONT_TITLE = ("Microsoft YaHei UI", 18, "bold")
    FONT_SUB = ("Microsoft YaHei UI", 9)
    FONT_STAT_NUM = ("Microsoft YaHei UI", 16, "bold")
    FONT_BTN = ("Microsoft YaHei UI", 11, "bold")

    def __init__(self, root):
        self.root = root
        self.root.withdraw()
        self.root.title("批量 TXT 压缩工具")
        self.root.resizable(False, False)
        self.root.geometry("580x720")

        ensure_logo_assets()

        self.colors = {
            "bg": "#eef2f7",
            "card": "#ffffff",
            "accent": "#5b6cf2",
            "accent_hover": "#4a5ae0",
            "accent_light": "#eef0ff",
            "text": "#1e293b",
            "muted": "#64748b",
            "border": "#e2e8f0",
            "input_bg": "#f8fafc",
            "success": "#10b981",
            "error": "#ef4444",
            "header_fg": "#ffffff",
        }

        self.root.configure(bg=self.colors["bg"])
        self._images = []
        self._setup_window_icon()

        self.style = ttk.Style()
        self.style.theme_use("clam")
        self._setup_ttk_styles()

        self.container = tk.Frame(root, bg=self.colors["bg"])
        self.container.pack(fill=tk.BOTH, expand=True, padx=24, pady=(20, 28))

        self.create_widgets()
        self._fit_window()
        self.root.deiconify()
        self.is_compressing = False
        self._is_closing = False
        self._ui_queue: queue.Queue = queue.Queue()
        self._compress_thread: Optional[threading.Thread] = None
        self.root.after(50, self._drain_ui_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _setup_window_icon(self):
        """设置任务栏 / 标题栏图标。"""
        ico = ASSETS_DIR / "logo.ico"
        try:
            if ico.exists():
                self.root.iconbitmap(str(ico))
        except tk.TclError:
            pass

    def _header_logo(self, parent) -> Optional[tk.Label]:
        """标题栏左侧 Logo（固定正方形，不拉伸）。"""
        path = ASSETS_DIR / "logo_header.png"
        if not path.exists():
            return None
        try:
            from PIL import Image, ImageTk

            pil_img = Image.open(path).convert("RGBA")
            if pil_img.size != (HEADER_LOGO_SIZE, HEADER_LOGO_SIZE):
                pil_img = pil_img.resize(
                    (HEADER_LOGO_SIZE, HEADER_LOGO_SIZE), Image.Resampling.LANCZOS
                )
            img = ImageTk.PhotoImage(pil_img)
        except Exception:
            try:
                img = tk.PhotoImage(file=str(path))
            except tk.TclError:
                return None
        self._images.append(img)
        return tk.Label(parent, image=img, bg=self.colors["accent"], borderwidth=0)

    def _fit_window(self):
        """按实际内容高度居中显示，避免底部按钮被裁切。"""
        self.root.update_idletasks()
        w = 580
        h = max(660, self.root.winfo_reqheight() + 12)
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _setup_ttk_styles(self):
        c = self.colors
        self.style.configure(
            "Card.TLabelframe",
            background=c["card"],
            bordercolor=c["border"],
            relief="flat",
        )
        self.style.configure(
            "Card.TLabelframe.Label",
            font=self.FONT_BOLD,
            foreground=c["text"],
            background=c["card"],
        )
        self.style.configure(
            "Custom.Horizontal.TProgressbar",
            troughcolor=c["border"],
            background=c["accent"],
            thickness=10,
            borderwidth=0,
            lightcolor=c["accent"],
            darkcolor=c["accent"],
        )

    def _card(self, parent, title: str) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(
            parent,
            text=f"  {title}  ",
            style="Card.TLabelframe",
            padding=(16, 12),
        )
        frame.pack(fill=tk.X, pady=(0, 14))
        inner = tk.Frame(frame, bg=self.colors["card"])
        inner.pack(fill=tk.X)
        return inner

    def _path_row(self, parent, label: str, browse_cmd):
        c = self.colors
        row = tk.Frame(parent, bg=c["card"])
        row.pack(fill=tk.X, pady=6)

        tk.Label(
            row,
            text=label,
            font=self.FONT,
            fg=c["text"],
            bg=c["card"],
            width=9,
            anchor="w",
        ).pack(side=tk.LEFT)

        entry = tk.Entry(
            row,
            font=self.FONT,
            bg=c["input_bg"],
            fg=c["text"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=c["border"],
            highlightcolor=c["accent"],
        )
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=6, padx=(4, 10))

        btn = tk.Button(
            row,
            text="浏览",
            font=self.FONT,
            fg=c["accent"],
            bg=c["accent_light"],
            activeforeground=c["accent_hover"],
            activebackground="#dfe3ff",
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=4,
            command=browse_cmd,
        )
        btn.pack(side=tk.RIGHT)

        return entry, btn

    def _flat_entry(self, parent, width=8, justify="center", initial=""):
        """与路径输入框一致的扁平输入框样式。"""
        c = self.colors
        entry = tk.Entry(
            parent,
            width=width,
            font=self.FONT,
            justify=justify,
            bg=c["input_bg"],
            fg=c["text"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=c["border"],
            highlightcolor=c["accent"],
        )
        if initial:
            entry.insert(0, initial)
        return entry

    def _stat_box(self, parent, title: str, initial: str):
        c = self.colors
        box = tk.Frame(
            parent,
            bg=c["card"],
            highlightbackground=c["border"],
            highlightthickness=1,
        )
        box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4)

        value_lbl = tk.Label(
            box,
            text=initial,
            font=self.FONT_STAT_NUM,
            fg=c["accent"],
            bg=c["card"],
        )
        value_lbl.pack(pady=(12, 0))

        tk.Label(
            box,
            text=title,
            font=self.FONT_SUB,
            fg=c["muted"],
            bg=c["card"],
        ).pack(pady=(0, 10))

        return value_lbl

    def create_widgets(self):
        c = self.colors

        # 顶部标题区（Logo + 文案）
        header = tk.Frame(self.container, bg=c["accent"], padx=20, pady=16)
        header.pack(fill=tk.X, pady=(0, 18))

        header_row = tk.Frame(header, bg=c["accent"])
        header_row.pack(fill=tk.X)

        logo_lbl = self._header_logo(header_row)
        if logo_lbl:
            logo_lbl.pack(side=tk.LEFT, padx=(0, 14), anchor="n")

        title_col = tk.Frame(header_row, bg=c["accent"])
        title_col.pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Label(
            title_col,
            text="批量 TXT 压缩",
            font=self.FONT_TITLE,
            fg=c["header_fg"],
            bg=c["accent"],
        ).pack(anchor="w")

        tk.Label(
            title_col,
            text="将文件夹内 txt 智能分批打包为 zip，自动合并过小的尾包",
            font=self.FONT_SUB,
            fg="#c7d2fe",
            bg=c["accent"],
        ).pack(anchor="w", pady=(6, 0))

        # 路径设置
        path_card = self._card(self.container, "文件夹")
        self.source_entry, self.source_btn = self._path_row(
            path_card, "源文件夹", self.select_source_folder
        )
        self.output_entry, self.output_btn = self._path_row(
            path_card, "输出目录", self.select_output_folder
        )

        # 压缩参数
        batch_card = self._card(self.container, "压缩设置")
        batch_row = tk.Frame(batch_card, bg=c["card"])
        batch_row.pack(fill=tk.X, pady=4)

        tk.Label(
            batch_row,
            text="每包上限",
            font=self.FONT,
            fg=c["text"],
            bg=c["card"],
            width=9,
            anchor="w",
        ).pack(side=tk.LEFT)

        self.batch_spin = self._flat_entry(batch_row, width=9, initial=str(DEFAULT_FILES_PER_ZIP))
        self.batch_spin.pack(side=tk.LEFT, ipady=6, padx=(4, 8))

        tk.Label(
            batch_row,
            text="个文件 / 包",
            font=self.FONT,
            fg=c["muted"],
            bg=c["card"],
        ).pack(side=tk.LEFT)

        # 进度与状态
        progress_card = tk.Frame(
            self.container,
            bg=c["card"],
            highlightbackground=c["border"],
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        progress_card.pack(fill=tk.X, pady=(0, 14))

        self.progress = ttk.Progressbar(
            progress_card,
            orient=tk.HORIZONTAL,
            mode="determinate",
            style="Custom.Horizontal.TProgressbar",
        )
        self.progress.pack(fill=tk.X)
        self.progress["value"] = 0

        status_row = tk.Frame(progress_card, bg=c["card"])
        status_row.pack(fill=tk.X, pady=(10, 0))

        self.status_dot = tk.Label(
            status_row,
            text="●",
            font=("Microsoft YaHei UI", 8),
            fg=c["accent"],
            bg=c["card"],
        )
        self.status_dot.pack(side=tk.LEFT)

        self.status_label = tk.Label(
            status_row,
            text="就绪，等待开始",
            font=self.FONT,
            fg=c["muted"],
            bg=c["card"],
            anchor="w",
        )
        self.status_label.pack(side=tk.LEFT, padx=(6, 0))

        # 统计卡片
        stats_outer = tk.Frame(self.container, bg=c["bg"])
        stats_outer.pack(fill=tk.X, pady=(0, 16))

        self.stat_values = {
            "total": self._stat_box(stats_outer, "文件总数", "0"),
            "zips": self._stat_box(stats_outer, "压缩包数", "0"),
            "current": self._stat_box(stats_outer, "当前进度", "0/0"),
        }

        tk.Label(
            self.container,
            text="提示：选择源文件夹后会自动填充「源目录\\压缩输出」",
            font=("Microsoft YaHei UI", 8),
            fg=c["muted"],
            bg=c["bg"],
        ).pack(anchor="w", pady=(4, 0))

        # 主按钮（留出上下边距，避免贴底被裁切）
        self.start_btn = tk.Button(
            self.container,
            text="开始压缩",
            font=self.FONT_BTN,
            fg="#ffffff",
            bg=c["accent"],
            activeforeground="#ffffff",
            activebackground=c["accent_hover"],
            relief="flat",
            cursor="hand2",
            height=2,
            command=self.start_compression,
        )
        self.start_btn.pack(fill=tk.X, pady=(12, 4))

    def show_info(self, title: str, message: str) -> None:
        StyledMessageBox.show(self.root, self.colors, "success", title, message)

    def show_warning(self, title: str, message: str) -> None:
        StyledMessageBox.show(self.root, self.colors, "warning", title, message)

    def show_error(self, title: str, message: str) -> None:
        StyledMessageBox.show(self.root, self.colors, "error", title, message)

    def ask_yes_no(self, title: str, message: str) -> bool:
        return (
            StyledMessageBox.show(
                self.root, self.colors, "question", title, message, buttons="yesno"
            )
            is True
        )

    def _run_on_ui(self, func):
        """在工作线程中安全地调度到主线程执行。"""
        if not self._is_closing:
            self._ui_queue.put(func)

    def _drain_ui_queue(self) -> None:
        if self._is_closing:
            return

        while True:
            try:
                func = self._ui_queue.get_nowait()
            except queue.Empty:
                break

            try:
                func()
            except tk.TclError:
                if self._is_closing:
                    return
                raise

        self.root.after(50, self._drain_ui_queue)

    def _sync_output_to_source(self, source_folder: str) -> None:
        """源文件夹变更时，输出目录同步为「源目录\\压缩输出」。"""
        self.output_entry.delete(0, tk.END)
        self.output_entry.insert(0, str(Path(source_folder) / "压缩输出"))

    def _release_root_grab(self) -> None:
        try:
            self.root.grab_release()
        except tk.TclError:
            pass

    def _on_close(self) -> None:
        if self.is_compressing:
            if not self.ask_yes_no("确认退出", "正在压缩，确定要退出吗？"):
                return
            self.is_compressing = False
        self._is_closing = True
        self._release_root_grab()
        self.root.destroy()

    def select_source_folder(self):
        folder = filedialog.askdirectory(title="选择源文件夹")
        if folder:
            self.source_entry.delete(0, tk.END)
            self.source_entry.insert(0, folder)
            self._sync_output_to_source(folder)

    def select_output_folder(self):
        folder = filedialog.askdirectory(title="选择输出文件夹")
        if folder:
            self.output_entry.delete(0, tk.END)
            self.output_entry.insert(0, folder)

    def start_compression(self):
        if self.is_compressing:
            return

        source_folder = self.source_entry.get().strip()
        output_folder = self.output_entry.get().strip()

        if not source_folder:
            self.show_warning("警告", "请选择源文件夹")
            return

        if not output_folder:
            self.show_warning("警告", "请选择输出文件夹")
            return

        try:
            batch_size = int(self.batch_spin.get().strip())
            if batch_size < MIN_FILES_PER_ZIP or batch_size > MAX_FILES_PER_ZIP:
                raise ValueError
        except ValueError:
            self.show_warning(
                "警告",
                f"每包上限请输入 {MIN_FILES_PER_ZIP}～{MAX_FILES_PER_ZIP} 之间的整数",
            )
            return

        source_path = Path(source_folder)
        if not source_path.exists():
            self.show_error("错误", "源文件夹不存在")
            return

        if not source_path.is_dir():
            self.show_error("错误", "源路径不是一个文件夹")
            return

        output_path = Path(output_folder)
        ok, err = is_writable_dir(output_path)
        if not ok:
            fallback = source_path / "压缩输出"
            fallback_ok, _ = is_writable_dir(fallback)
            if fallback_ok:
                use_fallback = self.ask_yes_no(
                    "无写入权限",
                    f"无法在以下位置写入：\n{output_folder}\n\n原因：{err}\n\n"
                    f"是否改用源文件夹下的子目录？\n{fallback}",
                )
                if use_fallback:
                    output_folder = str(fallback)
                    output_path = fallback
                    self.output_entry.delete(0, tk.END)
                    self.output_entry.insert(0, output_folder)
                else:
                    return
            else:
                self.show_error(
                    "错误",
                    f"无法写入输出文件夹：\n{output_folder}\n\n原因：{err}\n\n"
                    "请选择有写入权限的位置（例如桌面、文档或源文件夹所在磁盘）。",
                )
                return

        self.is_compressing = True
        self._set_controls_enabled(False)
        self.progress["value"] = 0
        self._set_stat("total", "…")
        self._set_stat("zips", "…")
        self._set_stat("current", "…")

        thread = threading.Thread(
            target=self.batch_compress_txt,
            args=(source_folder, output_folder, batch_size),
        )
        thread.daemon = True
        self._compress_thread = thread
        thread.start()

    def batch_compress_txt(self, source_folder, output_folder, files_per_zip):
        source_path = Path(source_folder)
        output_path = Path(output_folder)

        try:
            output_path.mkdir(parents=True, exist_ok=True)

            txt_files = [
                f
                for f in source_path.iterdir()
                if f.is_file() and f.suffix.lower() == ".txt"
            ]

            if not txt_files:
                self._run_on_ui(
                    lambda: (
                        self.update_status(
                            "错误", "源文件夹中没有找到任何 txt 文件", self.colors["error"]
                        ),
                        self.show_warning("提示", "源文件夹中没有找到任何 txt 文件"),
                        self.reset_ui(),
                    )
                )
                return

            total_files = len(txt_files)
            batch_sizes = compute_batch_sizes(total_files, files_per_zip)
            total_zips = len(batch_sizes)

            self._run_on_ui(
                lambda total=total_files, zips=total_zips: self._set_compress_totals(
                    total, zips
                )
            )

            start_idx = 0
            for i, batch_size in enumerate(batch_sizes):
                if not self.is_compressing:
                    break

                batch_files = txt_files[start_idx : start_idx + batch_size]
                start_idx += batch_size

                zip_name = f"part_{i+1:03d}.zip"
                zip_path = output_path / zip_name

                with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for file in batch_files:
                        try:
                            zf.write(file, arcname=file.name)
                        except PermissionError:
                            raise PermissionError(
                                f"无法读取文件（可能被占用或无权限）：{file.name}"
                            ) from None

                self._run_on_ui(
                    lambda current=i + 1, total=total_zips, name=zip_name: self._set_compress_progress(
                        current, total, name
                    )
                )

            if self.is_compressing:
                msg = (
                    f"压缩完成！\n\n"
                    f"共处理 {total_files} 个文件\n"
                    f"生成 {total_zips} 个压缩包"
                )
                self._run_on_ui(lambda m=msg: self._on_compress_success(m))
                return

        except Exception as e:
            err = str(e)
            self._run_on_ui(lambda m=err: self._on_compress_error(m))
            return

        self._run_on_ui(self.reset_ui)

    def _on_compress_success(self, message: str) -> None:
        self.update_status("完成", "所有文件已压缩完成", self.colors["success"])
        self.reset_ui()

    def _on_compress_error(self, message: str) -> None:
        self.update_status("错误", message, self.colors["error"])
        self.show_error("错误", message)
        self.reset_ui()

    def _set_compress_totals(self, total_files: int, total_zips: int) -> None:
        self._set_stat("total", str(total_files))
        self._set_stat("zips", str(total_zips))
        self.update_status("处理中", f"正在压缩 {total_files} 个文件…", self.colors["accent"])

    def _set_compress_progress(self, current: int, total_zips: int, zip_name: str) -> None:
        self.progress["value"] = (current / total_zips) * 100
        self._set_stat("current", f"{current}/{total_zips}")
        self.update_status("处理中", f"已生成 {zip_name}", self.colors["accent"])

    def _set_stat(self, key: str, value: str):
        self.stat_values[key].config(text=value)

    def update_status(self, title, message, color):
        self.status_dot.config(fg=color)
        self.status_label.config(text=f"{title} · {message}", fg=color)

    def _set_controls_enabled(self, enabled: bool):
        state = tk.NORMAL if enabled else tk.DISABLED
        entry_state = "normal" if enabled else "readonly"
        for w in (
            self.start_btn,
            self.source_btn,
            self.output_btn,
        ):
            w.config(state=state)
        self.source_entry.config(state=entry_state)
        self.output_entry.config(state=entry_state)
        self.batch_spin.config(state=entry_state)

    def reset_ui(self):
        self.is_compressing = False
        self._set_controls_enabled(True)
        if self.progress["value"] >= 100:
            self._set_stat("current", "完成")
        elif self.progress["value"] == 0:
            self._set_stat("total", "0")
            self._set_stat("zips", "0")
            self._set_stat("current", "0/0")
            self.update_status("就绪", "等待开始", self.colors["muted"])


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    app = CompressApp(root)
    root.mainloop()
