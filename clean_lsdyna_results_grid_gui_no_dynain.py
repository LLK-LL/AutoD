from pathlib import Path
import argparse
import threading
import queue
import re
import math
import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import ttk


# =========================
# 严格 LS-DYNA 结果文件规则
# =========================

KEEP_SUFFIXES = {
    ".k",
    ".key",
    ".dyn",
    ".inc",
    ".dat",
}


LSDYNA_RESULT_BASE_NAMES = {
    # Binary state/history/interface databases
    "d3plot",
    "d3part",
    "d3thdt",
    "intfor",
    "d3drfl",
    "d3drlf",
    "blstfor",
    "fsifor",
    "d3cpm",
    "d3ale",
    "d3eigv",
    "d3mode",
    "d3iter",
    "d3ssd",
    "d3spcm",
    "d3psd",
    "d3rms",
    "d3ftg",
    "d3acs",
    "d3crck",

    # Adaptive / split d3plot families
    "d3plotaa",
    "d3plotab",
    "d3plotac",
    "d3plotad",
    "d3plotae",
    "d3plotaf",
    "d3plotag",
    "d3plotah",
    "d3plotai",
    "d3plotaj",
    "d3plotak",
    "d3plotal",
    "d3plotam",
    "d3plotan",
    "d3plotao",
    "d3plotap",
    "d3plotaq",
    "d3plotar",
    "d3plotas",
    "d3plotat",
    "d3plotau",
    "d3plotav",
    "d3plotaw",
    "d3plotax",
    "d3plotay",
    "d3plotaz",

    # Restart / dump / plot-related generated files
    "d3dump",
    "d3full",
    "d3kil",
    "d3hsp",
    "d3echo",
    "d3prop",

    # LSDA / binout / dbout family
    "binout",
    "dbout",
    "lsda",

    # Common ASCII DATABASE files
    "abstat",
    "abstat_cpm",
    "atdout",
    "avsflt",
    "bearing",
    "bndout",
    "cpmsensor",
    "curvout",
    "dbfsi",
    "dbsensor",
    "dcfail",
    "deforc",
    "defgeo",
    "demassflow",
    "demflow",
    "disbout",
    "elout",
    "eloutdet",
    "gceout",
    "glstat",
    "h3out",
    "jntforc",
    "matsum",
    "mpgs",
    "ncforc",
    "nodfor",
    "nodout",
    "nodouthf",
    "pbstat",
    "pllyout",
    "prtube",
    "rbdout",
    "rcforc",
    "rwforc",
    "sbtout",
    "secforc",
    "sleout",
    "spcforc",
    "sphout",
    "ssstat",
    "sstat",
    "swforc",
    "tprint",
    "train_force",
    "trhist",

    # ALE / SALE / ICFD / FSI common outputs
    "alevfrc",
    "salevfrc",
    "salevfrc.lsda",
    "slefsi",
    "icfdout",
    "emout",
    "isout",
    "isstat",

    # Message / scratch files
    "messag",
    "mes",
    "scr",
    "adptmp",
}


LSDYNA_RESULT_EXACT_NAMES = {
    "status.out",
    "runrsf",
    "full_profile",
    "group_file",
    "lsrun",
    "part_des",
    "lspost.cfile",
    "post.msg",
    "lsruncommand.bat",


    "d3hsp",
    "message",
    "messag",
    "messag0",
    "messag1",
}


def should_keep(file_path: Path) -> bool:
    return file_path.suffix.lower() in KEEP_SUFFIXES


def is_adaptive_d3plot_family(name: str) -> bool:
    return re.fullmatch(r"d3plot[a-z]{2}(\d{1,3})?(\.\d+)?", name) is not None


def is_numbered_lsdyna_name(name: str, base: str) -> bool:
    escaped = re.escape(base)

    patterns = [
        rf"{escaped}\d{{1,4}}",
        rf"{escaped}\d{{1,4}}[a-z]",
        rf"{escaped}\d{{1,4}}\.\d+",
        rf"{escaped}\.\d{{1,4}}",
    ]

    return any(re.fullmatch(pattern, name) is not None for pattern in patterns)


def is_lsdyna_result_file(file_path: Path) -> bool:
    name = file_path.name.lower()

    if should_keep(file_path):
        return False

    if name in LSDYNA_RESULT_EXACT_NAMES:
        return True

    if name in LSDYNA_RESULT_BASE_NAMES:
        return True

    if is_adaptive_d3plot_family(name):
        return True

    for base in LSDYNA_RESULT_BASE_NAMES:
        if is_numbered_lsdyna_name(name, base):
            return True

    return False


def file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def format_size(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)

    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.2f} {unit}"
        value /= 1024

    return f"{size} B"


def short_text(text: str, max_len: int = 32) -> str:
    if len(text) <= max_len:
        return text
    return text[:max_len - 3] + "..."


# =========================
# 扫描数据结构
# =========================

class ScanNode:
    def __init__(self, path: Path):
        self.path = path
        self.files = []
        self.children = {}
        self.total_size = 0
        self.total_count = 0

    def add_file(self, file_path: Path):
        size = file_size(file_path)
        self.files.append(file_path)
        self.total_size += size
        self.total_count += 1

    def add_to_tree(self, root_path: Path, file_path: Path):
        try:
            relative_parts = file_path.parent.relative_to(root_path).parts
        except ValueError:
            return

        node = self
        for part in relative_parts:
            child_path = node.path / part
            if part not in node.children:
                node.children[part] = ScanNode(child_path)
            node = node.children[part]

        node.add_file(file_path)

    def finalize(self):
        for child in self.children.values():
            child.finalize()
            self.total_size += child.total_size
            self.total_count += child.total_count

    def all_files(self):
        result = list(self.files)
        for child in self.children.values():
            result.extend(child.all_files())
        return result


def iter_files_stream(root_path: Path):
    """
    使用 os.scandir 流式递归扫描，避免一次性 rglob 生成巨大列表。
    """
    stack = [root_path]

    while stack:
        current = stack.pop()

        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            yield Path(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue


class ScanCancelled(Exception):
    pass


def scan_lsdyna_results(root_path: Path, progress_callback=None, stop_event=None):
    root_node = ScanNode(root_path)
    scanned = 0
    matched = 0
    last_update = time.time()

    for file_path in iter_files_stream(root_path):
        if stop_event is not None and stop_event.is_set():
            raise ScanCancelled

        scanned += 1

        if is_lsdyna_result_file(file_path):
            matched += 1
            root_node.add_to_tree(root_path, file_path)

        now = time.time()
        if progress_callback and (scanned % 500 == 0 or now - last_update > 0.35):
            progress_callback(scanned, matched)
            last_update = now

    if progress_callback:
        progress_callback(scanned, matched)

    root_node.finalize()
    return root_node


# =========================
# 网格块布局
# =========================

def build_grid_blocks(items, canvas_width, min_cell_width=190, cell_height=105, gap=8):
    if not items:
        return [], 0

    usable_width = max(canvas_width - gap * 2, min_cell_width)
    columns = max(1, usable_width // (min_cell_width + gap))
    cell_width = max(min_cell_width, int((usable_width - gap * (columns - 1)) / columns))

    rects = []

    for index, item in enumerate(items):
        row = index // columns
        col = index % columns

        x = gap + col * (cell_width + gap)
        y = gap + row * (cell_height + gap)

        rects.append((x, y, cell_width, cell_height, item))

    rows = math.ceil(len(items) / columns)
    total_height = gap + rows * (cell_height + gap)

    return rects, total_height


# =========================
# 删除逻辑
# =========================

def delete_files(files, progress_callback=None):
    deleted_count = 0
    failed = []
    total = len(files)

    for index, file_path in enumerate(files, start=1):
        try:
            file_path.unlink()
            deleted_count += 1
        except Exception as e:
            failed.append((file_path, e))

        if progress_callback and (index % 20 == 0 or index == total):
            progress_callback(index, total)

    return deleted_count, failed


# =========================
# CLI
# =========================

def run_cli(path: str, do_delete: bool):
    root = Path(path)

    if not root.exists():
        print(f"[错误] 路径不存在: {root}")
        return

    if not root.is_dir():
        print(f"[错误] 不是文件夹路径: {root}")
        return

    root_node = scan_lsdyna_results(root)
    files = root_node.all_files()

    if not files:
        print("[完成] 没有找到 LS-DYNA 结果文件。")
        return

    print(f"[扫描完成] 找到 {len(files)} 个 LS-DYNA 结果文件，总大小 {format_size(root_node.total_size)}：\n")

    for file_path in files:
        print(file_path)

    if not do_delete:
        print("\n[预览模式] 未删除任何文件。")
        print("确认无误后，使用 --delete 执行真正删除。")
        return

    deleted_count, failed = delete_files(files)

    for file_path, error in failed:
        print(f"[删除失败] {file_path} -> {error}")

    print(f"\n[完成] 已删除 {deleted_count} 个文件。")


# =========================
# GUI
# =========================

class TreemapCleanerGUI:
    LISTBOX_BATCH_SIZE = 300

    def __init__(self, master):
        self.master = master
        self.master.title("LS-DYNA 结果文件块状清理工具")
        self.master.geometry("1220x735")
        self.master.protocol("WM_DELETE_WINDOW", self.on_close)

        self.root_node = None
        self.current_node = None
        self.active_node = None
        self.selected_nodes = set()
        self.rect_items = {}
        self.listbox_files = []
        self.is_running = False
        self.is_scanning = False
        self.is_closed = False
        self.scan_stop_event = threading.Event()
        self.ui_queue = queue.Queue()

        self.list_populate_token = 0

        self.path_var = tk.StringVar()
        self.status_var = tk.StringVar(value="请选择路径并扫描")
        self.progress_var = tk.DoubleVar(value=0)

        self.build_ui()
        self.master.after(100, self.process_ui_queue)

    def build_ui(self):
        top = tk.Frame(self.master)
        top.pack(fill="x", padx=8, pady=8)

        tk.Label(top, text="路径：").pack(side="left")

        self.path_entry = tk.Entry(top, textvariable=self.path_var)
        self.path_entry.pack(side="left", fill="x", expand=True, padx=5)

        self.browse_button = tk.Button(top, text="浏览", command=self.browse_path, width=10)
        self.browse_button.pack(side="left", padx=3)

        self.scan_button = tk.Button(top, text="扫描", command=self.scan_async, width=10)
        self.scan_button.pack(side="left", padx=3)

        self.stop_scan_button = tk.Button(top, text="停止扫描", command=self.stop_scan, width=10, state="disabled")
        self.stop_scan_button.pack(side="left", padx=3)

        self.up_button = tk.Button(top, text="返回上级", command=self.go_parent, width=10)
        self.up_button.pack(side="left", padx=3)

        mid = tk.PanedWindow(self.master, orient="horizontal", sashrelief="raised")
        mid.pack(fill="both", expand=True, padx=8, pady=4)

        left = tk.Frame(mid)
        right = tk.Frame(mid)
        mid.add(left, minsize=720)
        mid.add(right, minsize=390)

        self.path_label = tk.Label(left, text="当前块状视图：未扫描", anchor="w")
        self.path_label.pack(fill="x", pady=3)

        canvas_frame = tk.Frame(left)
        canvas_frame.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_frame, bg="white", highlightthickness=1, highlightbackground="#999999")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.canvas_scroll_y = tk.Scrollbar(canvas_frame, orient="vertical", command=self.canvas.yview)
        self.canvas_scroll_y.pack(side="right", fill="y")

        self.canvas.config(yscrollcommand=self.canvas_scroll_y.set)

        self.canvas.bind("<Button-1>", self.on_canvas_click)
        self.canvas.bind("<Double-Button-1>", self.on_canvas_double_click)
        self.canvas.bind("<Configure>", lambda event: self.draw_treemap())
        self.canvas.bind("<MouseWheel>", self.on_mousewheel)

        right_top = tk.Frame(right)
        right_top.pack(fill="x", pady=3)

        self.selected_label = tk.Label(right_top, text="选中块：无", anchor="w", justify="left")
        self.selected_label.pack(fill="x")

        list_frame = tk.Frame(right)
        list_frame.pack(fill="both", expand=True)

        self.file_listbox = tk.Listbox(list_frame, selectmode="extended")
        self.file_listbox.pack(side="left", fill="both", expand=True)

        scroll_y = tk.Scrollbar(list_frame, orient="vertical", command=self.file_listbox.yview)
        scroll_y.pack(side="right", fill="y")
        self.file_listbox.config(yscrollcommand=scroll_y.set)

        right_buttons_1 = tk.Frame(right)
        right_buttons_1.pack(fill="x", pady=3)

        self.select_all_button = tk.Button(right_buttons_1, text="全选文件", command=self.select_all_files, width=12)
        self.select_all_button.pack(side="left", padx=3)

        self.clear_select_button = tk.Button(right_buttons_1, text="取消文件选择", command=self.clear_file_selection, width=14)
        self.clear_select_button.pack(side="left", padx=3)

        self.delete_selected_files_button = tk.Button(
            right_buttons_1,
            text="删除选中文件",
            command=self.delete_selected_files_async,
            width=14
        )
        self.delete_selected_files_button.pack(side="left", padx=3)

        right_buttons_2 = tk.Frame(right)
        right_buttons_2.pack(fill="x", pady=3)

        self.clear_block_select_button = tk.Button(
            right_buttons_2,
            text="清空块选择",
            command=self.clear_block_selection,
            width=14
        )
        self.clear_block_select_button.pack(side="left", padx=3)

        self.delete_blocks_button = tk.Button(
            right_buttons_2,
            text="删除选中块全部结果",
            command=self.delete_selected_blocks_async,
            width=20
        )
        self.delete_blocks_button.pack(side="left", padx=3)

        self.progress_bar = ttk.Progressbar(
            self.master,
            variable=self.progress_var,
            maximum=100,
            mode="determinate"
        )
        self.progress_bar.pack(fill="x", padx=8, pady=3)

        tk.Label(self.master, textvariable=self.status_var, anchor="w").pack(fill="x", padx=8, pady=5)

    def on_close(self):
        self.is_closed = True
        try:
            self.master.destroy()
        except tk.TclError:
            pass

    def on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def set_running(self, running: bool, scanning: bool = False):
        self.is_running = running
        self.is_scanning = scanning

        normal_state = "disabled" if running else "normal"

        for widget in [
            self.browse_button,
            self.scan_button,
            self.up_button,
            self.select_all_button,
            self.clear_select_button,
            self.delete_selected_files_button,
            self.clear_block_select_button,
            self.delete_blocks_button,
        ]:
            try:
                widget.config(state=normal_state)
            except tk.TclError:
                pass

        try:
            self.stop_scan_button.config(state="normal" if scanning else "disabled")
        except tk.TclError:
            pass

    def set_progress_mode(self, mode: str):
        try:
            self.progress_bar.stop()
            self.progress_bar.config(mode=mode)
            self.progress_var.set(0)
            if mode == "indeterminate":
                self.progress_bar.start(12)
        except tk.TclError:
            pass

    def browse_path(self):
        if self.is_running:
            return

        folder = filedialog.askdirectory(title="选择需要扫描的文件夹")
        if folder:
            if folder != self.path_var.get().strip():
                self.clear_scan_results()
            self.path_var.set(folder)
            self.status_var.set("已重新选择路径，请点击“扫描”")

    def clear_scan_results(self):
        self.root_node = None
        self.current_node = None
        self.active_node = None
        self.selected_nodes.clear()
        self.rect_items.clear()
        self.listbox_files = []
        self.list_populate_token += 1

        try:
            self.canvas.delete("all")
            self.canvas.config(scrollregion=(0, 0, 0, 0))
            self.file_listbox.delete(0, tk.END)
            self.path_label.config(text="当前块状视图：未扫描")
            self.selected_label.config(text="选中块：无")
            self.progress_bar.stop()
            self.progress_bar.config(mode="determinate")
            self.progress_var.set(0)
        except tk.TclError:
            pass

    def stop_scan(self):
        if not self.is_scanning:
            return

        self.scan_stop_event.set()
        self.status_var.set("正在停止扫描，请稍候...")
        try:
            self.stop_scan_button.config(state="disabled")
        except tk.TclError:
            pass

    def get_root_path(self):
        path = self.path_var.get().strip()

        if not path:
            messagebox.showwarning("提示", "请先输入或选择文件夹路径。")
            return None

        root = Path(path)

        if not root.exists():
            messagebox.showerror("错误", f"路径不存在：\n{root}")
            return None

        if not root.is_dir():
            messagebox.showerror("错误", f"该路径不是文件夹：\n{root}")
            return None

        return root

    def queue_put(self, action, value=None):
        if not self.is_closed:
            self.ui_queue.put((action, value))

    def process_ui_queue(self):
        if self.is_closed:
            return

        try:
            processed = 0
            while processed < 80:
                action, value = self.ui_queue.get_nowait()
                processed += 1

                if action == "status":
                    self.status_var.set(value)
                elif action == "progress":
                    self.progress_var.set(value)
                elif action == "scan_done":
                    self.progress_bar.stop()
                    self.progress_bar.config(mode="determinate")
                    self.progress_var.set(100)

                    self.root_node = value
                    self.current_node = value
                    self.active_node = None
                    self.selected_nodes = set()
                    self.refresh_all()
                    self.status_var.set(
                        f"扫描完成：找到 {value.total_count} 个 LS-DYNA 结果文件，总大小 {format_size(value.total_size)}。请在左侧选择块。"
                    )
                    self.set_running(False, scanning=False)
                elif action == "scan_cancelled":
                    self.progress_bar.stop()
                    self.progress_bar.config(mode="determinate")
                    self.progress_var.set(0)
                    self.status_var.set("扫描已停止，当前扫描结果已清空")
                    self.clear_scan_results()
                    self.set_running(False, scanning=False)
                elif action == "delete_done":
                    self.progress_bar.stop()
                    self.progress_bar.config(mode="determinate")
                    deleted_count, failed = value
                    self.after_delete_refresh(deleted_count, failed)
                    self.set_running(False, scanning=False)
                elif action == "done":
                    self.progress_bar.stop()
                    self.progress_bar.config(mode="determinate")
                    self.set_running(False, scanning=False)

        except queue.Empty:
            pass

        self.master.after(100, self.process_ui_queue)

    def scan_async(self):
        if self.is_running:
            return

        root = self.get_root_path()
        if root is None:
            return

        self.clear_scan_results()
        self.scan_stop_event.clear()
        self.set_running(True, scanning=True)
        self.set_progress_mode("indeterminate")
        self.status_var.set("正在扫描，请稍候...")

        thread = threading.Thread(target=self.scan_worker, args=(root,), daemon=True)
        thread.start()

    def scan_worker(self, root):
        try:
            def progress_callback(scanned, matched):
                self.queue_put("status", f"正在扫描：已检查 {scanned} 个文件，识别到 {matched} 个 LS-DYNA 结果文件")

            root_node = scan_lsdyna_results(root, progress_callback, self.scan_stop_event)

            self.queue_put(
                "status",
                f"扫描完成：找到 {root_node.total_count} 个 LS-DYNA 结果文件，总大小 {format_size(root_node.total_size)}"
            )
            self.queue_put("scan_done", root_node)

        except ScanCancelled:
            self.queue_put("scan_cancelled")
        except Exception as e:
            self.queue_put("status", f"扫描失败：{e}")
            self.queue_put("done")

    def refresh_all(self):
        self.draw_treemap()
        self.refresh_file_list()

    def draw_treemap(self):
        try:
            self.canvas.delete("all")
            self.rect_items.clear()
        except tk.TclError:
            return

        if not self.current_node:
            return

        canvas_width = max(self.canvas.winfo_width(), 760)

        self.path_label.config(
            text=f"当前块状视图：{self.current_node.path} | "
                 f"{self.current_node.total_count} 个结果文件 | {format_size(self.current_node.total_size)}"
        )

        items = []

        if self.current_node.files:
            files_size = sum(file_size(file) for file in self.current_node.files)
            items.append(("当前文件夹文件", files_size, self.current_node))

        children = sorted(
            [child for child in self.current_node.children.values() if child.total_count > 0],
            key=lambda node: node.total_size,
            reverse=True
        )

        for child in children:
            items.append((child.path.name, child.total_size, child))

        if not items:
            self.canvas.create_text(
                canvas_width // 2,
                160,
                text="当前文件夹下没有 LS-DYNA 结果文件",
                fill="gray"
            )
            self.canvas.config(scrollregion=(0, 0, canvas_width, 360))
            return

        rects, total_height = build_grid_blocks(items, canvas_width)
        self.canvas.config(scrollregion=(0, 0, canvas_width, total_height + 20))

        colors = [
            "#f4b183", "#ffd966", "#a9d18e", "#9dc3e6", "#c6e0b4",
            "#f8cbad", "#bdd7ee", "#d9ead3", "#fce4d6", "#d6dce5",
            "#e2f0d9", "#deeaf6", "#fff2cc", "#eadcf8"
        ]

        for i, (x, y, rw, rh, item) in enumerate(rects):
            label, size, node = item
            color = colors[i % len(colors)]

            if node in self.selected_nodes:
                outline = "#d62728"
                width = 3
            else:
                outline = "#666666"
                width = 1

            rect_id = self.canvas.create_rectangle(
                x,
                y,
                x + rw,
                y + rh,
                fill=color,
                outline=outline,
                width=width
            )

            title = short_text(label, 28)
            text = f"{title}\n文件数: {node.total_count}\n大小: {format_size(size)}"

            text_id = self.canvas.create_text(
                x + rw / 2,
                y + rh / 2,
                text=text,
                width=max(90, rw - 14),
                font=("Microsoft YaHei UI", 9),
                justify="center"
            )

            self.rect_items[rect_id] = node
            self.rect_items[text_id] = node

    def get_node_from_canvas_event(self, event):
        canvas_y = self.canvas.canvasy(event.y)
        canvas_x = self.canvas.canvasx(event.x)
        item_ids = self.canvas.find_overlapping(canvas_x, canvas_y, canvas_x, canvas_y)

        for item_id in item_ids:
            if item_id in self.rect_items:
                return self.rect_items[item_id]

        return None

    def on_canvas_click(self, event):
        if self.is_running:
            return

        node = self.get_node_from_canvas_event(event)

        if node:
            if node in self.selected_nodes:
                self.selected_nodes.remove(node)

                if self.active_node is node:
                    self.active_node = next(iter(self.selected_nodes), None)
            else:
                self.selected_nodes.add(node)
                self.active_node = node

            if not self.selected_nodes:
                self.active_node = None

            self.refresh_all()

    def on_canvas_double_click(self, event):
        if self.is_running:
            return

        node = self.get_node_from_canvas_event(event)

        if node:
            self.current_node = node
            self.active_node = None
            self.selected_nodes = set()
            self.canvas.yview_moveto(0)
            self.refresh_all()

    def go_parent(self):
        if self.is_running or not self.current_node or not self.root_node:
            return

        if self.current_node.path == self.root_node.path:
            return

        parent_path = self.current_node.path.parent
        parent_node = self.find_node_by_path(self.root_node, parent_path)

        if parent_node:
            self.current_node = parent_node
            self.active_node = None
            self.selected_nodes = set()
            self.canvas.yview_moveto(0)
            self.refresh_all()

    def find_node_by_path(self, node, target_path):
        if node.path == target_path:
            return node

        for child in node.children.values():
            result = self.find_node_by_path(child, target_path)
            if result:
                return result

        return None

    def selected_block_files(self):
        files = []
        seen = set()

        for node in self.selected_nodes:
            for file_path in node.all_files():
                if file_path not in seen:
                    files.append(file_path)
                    seen.add(file_path)

        return sorted(files)

    def refresh_file_list(self):
        self.list_populate_token += 1
        token = self.list_populate_token

        try:
            self.file_listbox.delete(0, tk.END)
        except tk.TclError:
            return

        self.listbox_files = self.selected_block_files()

        if not self.selected_nodes:
            self.active_node = None
            self.selected_label.config(text="选中块：无")
            self.status_var.set("当前未选择任何块")
            return

        files = self.listbox_files
        total_size = sum(file_size(file) for file in files)
        if self.active_node not in self.selected_nodes:
            self.active_node = next(iter(self.selected_nodes), None)

        active_text = str(self.active_node.path) if self.active_node else "无"

        self.selected_label.config(
            text=f"选中块数量：{len(self.selected_nodes)}\n"
                 f"当前活动块：{active_text}\n"
                 f"结果文件：{len(files)} 个，总大小：{format_size(total_size)}"
        )

        base_path = self.current_node.path if self.current_node else None
        self.populate_listbox_chunked(files, base_path, token, 0)

    def populate_listbox_chunked(self, files, base_path, token, start_index):
        if self.is_closed or token != self.list_populate_token:
            return

        end_index = min(start_index + self.LISTBOX_BATCH_SIZE, len(files))

        try:
            for file_path in files[start_index:end_index]:
                if base_path:
                    try:
                        rel = file_path.relative_to(base_path)
                    except ValueError:
                        rel = file_path
                else:
                    rel = file_path

                self.file_listbox.insert(tk.END, f"{rel}    [{format_size(file_size(file_path))}]")
        except tk.TclError:
            return

        if end_index < len(files):
            self.status_var.set(f"正在加载右侧文件列表：{end_index}/{len(files)}")
            self.master.after(
                1,
                lambda: self.populate_listbox_chunked(files, base_path, token, end_index)
            )
        else:
            self.status_var.set(f"文件列表加载完成：{len(files)} 个文件")

    def select_all_files(self):
        self.file_listbox.select_set(0, tk.END)

    def clear_file_selection(self):
        self.file_listbox.selection_clear(0, tk.END)

    def clear_block_selection(self):
        if self.is_running:
            return

        self.selected_nodes.clear()
        self.active_node = None
        self.refresh_all()

    def delete_selected_files_async(self):
        if self.is_running:
            return

        indices = list(self.file_listbox.curselection())

        if not indices:
            messagebox.showwarning("提示", "请先在右侧列表中选择要删除的文件。")
            return

        files = [self.listbox_files[i] for i in indices if i < len(self.listbox_files)]

        confirm = messagebox.askyesno(
            "确认删除",
            f"确定删除选中的 {len(files)} 个 LS-DYNA 结果文件吗？\n\n该操作不可撤销。"
        )

        if not confirm:
            return

        self.start_delete(files)

    def delete_selected_blocks_async(self):
        if self.is_running:
            return

        if not self.selected_nodes:
            messagebox.showwarning("提示", "请先在左侧选择一个或多个文件夹块。")
            return

        files = self.selected_block_files()

        if not files:
            messagebox.showinfo("提示", "选中块下没有可删除的 LS-DYNA 结果文件。")
            return

        confirm = messagebox.askyesno(
            "确认删除",
            f"确定删除左侧选中块下的全部 LS-DYNA 结果文件吗？\n\n"
            f"选中块数量：{len(self.selected_nodes)}\n"
            f"文件数：{len(files)}\n"
            f"总大小：{format_size(sum(file_size(file) for file in files))}\n\n"
            "该操作不可撤销。"
        )

        if not confirm:
            return

        self.start_delete(files)

    def start_delete(self, files):
        self.set_running(True, scanning=False)
        self.set_progress_mode("determinate")
        self.progress_var.set(0)
        self.status_var.set("正在删除...")

        thread = threading.Thread(target=self.delete_worker, args=(files,), daemon=True)
        thread.start()

    def delete_worker(self, files):
        try:
            def progress_callback(index, total):
                if total:
                    self.queue_put("progress", index / total * 100)
                    self.queue_put("status", f"正在删除文件：{index}/{total}")

            deleted_count, failed = delete_files(files, progress_callback)
            self.queue_put("delete_done", (deleted_count, failed))

        except Exception as e:
            self.queue_put("status", f"删除失败：{e}")
            self.queue_put("done")

    def after_delete_refresh(self, deleted_count, failed):
        if failed:
            messagebox.showwarning(
                "删除完成但存在失败项",
                f"成功删除 {deleted_count} 个文件，失败 {len(failed)} 个。"
            )
        else:
            messagebox.showinfo("删除完成", f"成功删除 {deleted_count} 个文件。")

        root = self.get_root_path()
        if root is None:
            return

        self.scan_stop_event.clear()
        self.set_running(True, scanning=True)
        self.set_progress_mode("indeterminate")
        thread = threading.Thread(target=self.scan_worker, args=(root,), daemon=True)
        thread.start()


def run_gui():
    root = tk.Tk()
    TreemapCleanerGUI(root)
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(
        description="LS-DYNA 结果文件块状清理工具"
    )
    parser.add_argument(
        "path",
        nargs="?",
        help="需要清理的目录路径；不输入路径时启动 GUI"
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="命令行模式下真正执行删除；不加该参数时只预览"
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="启动 GUI 界面"
    )

    args = parser.parse_args()

    if args.gui or not args.path:
        run_gui()
    else:
        run_cli(args.path, args.delete)


if __name__ == "__main__":
    main()
