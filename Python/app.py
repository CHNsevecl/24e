"""三子棋定位界面。运行 python3 Python/app.py，识别由 build/ps 完成。"""
import json
import os
import subprocess
import tempfile
import tkinter as tk
import cv2
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from pprint import pformat
from game import NAMES, cell_center, clicked_cell, decide
from monitor import BoardGuard, Camera
from pathlib import Path
from tkinter import filedialog, ttk, messagebox

ROOT = Path(__file__).resolve().parents[1]
RECORD = Path(__file__).with_name("last_game.py")
PROGRAM = ROOT / "build" / "ps"
INK, TEAL, BG = "#193439", "#087565", "#eef4f2"


def machine_point(point):
    x, y = point
    return 105 - x, y


def send_uart(device, baud, number, pickup, target):
    pickup, target = machine_point(pickup), machine_point(target)
    args = [str(PROGRAM), "--uart", device, str(baud),
            *map(str, (number, *pickup, *target))]
    result = subprocess.run(args, capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "串口写入失败")


def scan(source=None, mode="green"):
    if not PROGRAM.is_file():
        raise RuntimeError("缺少 build/ps，请先编译 C++ 项目")
    command = [str(PROGRAM), "--scan"]
    if mode == "blue":
        command.append("--blue")
    if source:
        command.append(str(Path(source).resolve()))
    # C++ 输出仅用于本次进程间传递。
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(command, cwd=tmp, capture_output=True, text=True,
                                errors="replace", timeout=30)
        if result.returncode:
            lines = (result.stderr.strip() or result.stdout.strip()).splitlines()
            raise RuntimeError(lines[-1] if lines else "识别失败，请检查摄像头和画面")
        folder = Path(tmp)
        data = json.loads((folder / "positions.json").read_text(encoding="utf-8"))
        if not (folder / "warped.png").is_file():
            raise RuntimeError("没有生成校正图")
        return data, (folder / "warped.png").read_bytes()


def save_state(state):
    temp = RECORD.with_suffix(".tmp")
    temp.write_text("# 关闭窗口时记录的最后一次有效棋局，坐标单位为 px。\n" +
                    "".join(f"{key} = {pformat(value, width=95)}\n" for key, value in state.items()),
                    encoding="utf-8")
    temp.replace(RECORD)


class App:
    def __init__(self, root):
        self.root = root
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stream = Camera(PROGRAM, origin=True)
        self.guard = self.check = None
        self.alarm = False
        self.correcting = False
        self.correction_failed = False
        root.title("三子棋 · 棋子定位")
        root.configure(bg=BG)
        root.resizable(True, True)
        root.geometry(f"{min(960, root.winfo_screenwidth()-30)}x{min(780, root.winfo_screenheight()-90)}")
        root.attributes("-zoomed", True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)  # 顶栏和串口区使用所需高度，棋盘占剩余空间
        self.scale = 1
        self.board_image = None
        bar = tk.Frame(root, bg=BG)
        bar.grid(row=0, column=0, sticky="ew", padx=12, pady=6)
        tk.Label(bar, text="棋子定位", font=("", 17, "bold"), bg=BG, fg=INK).pack(side="left")
        self.machine = tk.StringVar(value="black")
        self.state = self.data = None
        self.closing = False
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.manual = False
        self.selected = None
        self.play_buttons = []
        for color, label in (("black", "机器执黑"), ("white", "机器执白"),
                             ("manual", "手动摆放（1、2 问）")):
            button = ttk.Radiobutton(bar, text=label, variable=self.machine, value=color,
                                     command=self.switch_play)
            button.pack(side="left", padx=5)
            self.play_buttons.append(button)
        self.auto_reply = tk.BooleanVar(value=True)
        self.auto_button = ttk.Checkbutton(bar, text="自动应答", variable=self.auto_reply,
                                           command=self.reply_mode_changed)
        self.auto_button.pack(side="right")
        modes = tk.Frame(root, bg=BG)
        modes.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        self.camera = tk.Button(modes, text="拍照并自动发送", command=self.start, bg=TEAL,
                                fg="white", relief="flat", padx=10, pady=4)
        self.camera.pack(side="right")
        self.file = tk.Button(modes, text="打开原图", command=self.choose, bg="white",
                              fg=INK, relief="flat", padx=8, pady=4)
        self.file.pack(side="right", padx=5)
        tk.Label(modes, text="棋盘模式", bg=BG, fg=INK).pack(side="left")
        self.mode = tk.StringVar(value="green")
        self.mode_buttons = []
        for key, label in (("green", "普通 · 绿色棋盘"), ("blue", "旋转 45° · 蓝色棋盘")):
            button = ttk.Radiobutton(modes, text=label, value=key, variable=self.mode,
                                     command=self.switch_mode)
            button.pack(side="left", padx=10)
            self.mode_buttons.append(button)
        self.active_mode = self.mode.get()
        ttk.Button(modes, text="原画", command=lambda: self.pool.submit(self.stream.show_origin),
                   width=5).pack(side="left")
        body = tk.Frame(root, bg=BG)
        body.grid(row=2, column=0, sticky="nsew", padx=12)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        viewport = tk.Frame(body, bg="#dce9e5")
        viewport.grid(row=0, column=0, sticky="nsew")
        self.canvas = tk.Canvas(viewport, bg="#dce9e5", highlightthickness=0)
        self.canvas.place(relx=.5, rely=.5, anchor="center", width=210, height=297)
        viewport.bind("<Configure>", self.resize_board)
        self.canvas.bind("<Button-1>", self.select_placement)
        self.canvas.create_text(105*self.scale, 148*self.scale, text="拍照或打开整张原图", fill=INK)
        panel = tk.Frame(body, bg="white", padx=10, pady=6)
        panel.grid(row=0, column=1, sticky="ns", padx=(10, 0))
        self.summary = tk.Label(panel, text="等待识别", bg="white", fg=INK, font=("", 12, "bold"))
        self.summary.pack(anchor="w", pady=(0, 10))
        self.banner = tk.Label(panel, bg=TEAL, fg="white", font=("", 16, "bold"), pady=8)
        self.table = ttk.Treeview(panel, columns=("piece","cell","x","y"),
                                  show="headings", height=10, selectmode="none")
        for key, label in zip(self.table["columns"], ("棋子", "位置", "X", "Y")):
            self.table.heading(key, text=label)
            self.table.column(key, width=76, anchor="center")
        self.table.tag_configure("inside", background="#dff4ed", foreground=TEAL)
        tk.Label(panel, text="A4 左上角为原点 · X 向右，Y 向下（px）",
                 bg="white", fg="#536b69").pack(side="bottom", pady=(4, 0))
        scroll = ttk.Scrollbar(panel, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        foot = tk.Frame(root, bg=BG)
        foot.grid(row=3, column=0, sticky="ew", padx=12, pady=4)
        self.status = tk.Label(foot, text="黑棋先手，退出时记录最后一次有效棋局", bg=BG,
                               fg=TEAL, wraplength=440, justify="left")
        self.status.pack(side="left")
        self.recheck = ttk.Button(foot, text="重新检测恢复", command=self.recheck_recovery,
                                  state="disabled")
        self.recheck.pack(side="right")
        self.rechecking = False
        self.notice = tk.Label(root, text="拍照确认棋局后开始监测", bg=BG, fg=INK, pady=4)
        self.notice.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 4))
        uart = tk.Frame(root, bg=BG)
        uart.grid(row=5, column=0, sticky="ew", padx=12, pady=(0, 8))
        self.device = tk.StringVar(value="/dev/serial0")
        self.baud = tk.StringVar(value="115200")
        ttk.Entry(uart, textvariable=self.device, width=16).pack(side="left")
        ttk.Combobox(uart, textvariable=self.baud, width=7, state="readonly",
                     values=(9600, 19200, 38400, 57600, 115200)).pack(side="left", padx=6)
        self.preview = tk.Label(uart, bg=BG, fg=INK, justify="left", font=("Monospace", 10))
        self.preview.config(height=2)
        self.send_button = ttk.Button(uart, text="发送本步", command=self.send, state="disabled")
        self.send_button.pack(side="right")
        self.retry = ttk.Button(uart, text="重新发送", command=lambda: self.send(True),
                                state="disabled")
        self.retry.pack(side="right", padx=4)
        self.preview.pack(side="left", fill="x", expand=True)
        uart.bind("<Configure>", self.layout_preview)
        self.pending = None
        self.sent = False
        self.pool.submit(self.stream.start)
        self.root.after(350, self.monitor)

    def layout_preview(self, event):
        # 窄屏时让两行坐标独占一行，不挤掉发送按钮。
        below = event.width < 700
        side = "bottom" if below else "left"
        if self.preview.pack_info()["side"] != side:
            self.preview.pack_forget()
            if below:
                self.preview.pack(side="bottom", fill="x", before=event.widget.pack_slaves()[0])
            else:
                self.preview.pack(side="left", fill="x", expand=True)

    def resize_board(self, event):
        scale = min(event.width / 210, event.height / 297)
        if scale <= 0 or scale == self.scale:
            return
        ratio = scale / self.scale
        self.canvas.scale("all", 0, 0, ratio, ratio)
        self.scale = scale
        self.canvas.place_configure(width=round(210*scale), height=round(297*scale))
        if self.board_image is not None:
            self.draw_photo()

    def draw_photo(self):
        size = (max(1, round(210*self.scale)), max(1, round(297*self.scale)))
        pixels = cv2.resize(self.board_image, size, interpolation=cv2.INTER_LINEAR)
        self.photo = tk.PhotoImage(data=cv2.imencode(".png", pixels)[1].tobytes(), format="png")
        self.canvas.delete("photo")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw", tags="photo")
        self.canvas.tag_lower("photo")

    def switch_play(self):
        manual = self.machine.get() == "manual"
        if manual == self.manual:
            if self.data and self.state["machine"] != self.machine.get():
                self.reset_view()
            return
        self.manual = manual
        self.auto_button.config(state="disabled" if manual else "normal")
        self.camera.config(text="拍照识别" if manual else "拍照并自动发送")
        self.canvas.config(cursor="hand2" if manual else "")
        self.reset_view()

    def reply_mode_changed(self):
        if self.guard:
            self.check = None
            self.guard.pause()
            if not self.alarm and self.state["turn"] != self.machine.get():
                self.status.config(text=self.wait_message(), fg=TEAL)

    def wait_message(self):
        return ("等待玩家落子，确认后自动应答" if self.auto_reply.get()
                else "玩家落子后，请按「拍照并自动发送」")

    def switch_mode(self):
        if self.mode.get() == self.active_mode:
            return
        self.active_mode = self.mode.get()
        self.reset_view()

    def reset_view(self):
        self.board_image = None
        self.selected = None
        self.guard = self.check = self.data = None
        self.rechecking = False
        self.recheck.config(state="disabled")
        self.alarm = self.sent = self.correcting = self.correction_failed = False
        self.prepare_send()
        self.canvas.delete("all")
        self.table.delete(*self.table.get_children())
        self.banner.pack_forget()
        self.summary.config(text="等待识别")
        self.status.config(text="模式已切换，请重新拍照或打开原图", fg=TEAL)
        self.notice.config(text="第 1 问选黑棋放到 5 号格 · 第 2 问依次摆放两黑两白"
                           if self.manual else "拍照确认棋局后开始监测", bg=BG, fg=INK)

    def set_busy(self, busy):
        self.auto_button.config(state="disabled" if busy or self.manual else "normal")
        for widget in (self.camera, self.file, *self.mode_buttons, *self.play_buttons):
            widget.config(state="disabled" if busy else "normal")
        self.recheck.config(state="normal" if self.guard and not busy and not self.rechecking
                            else "disabled")

    def recheck_recovery(self):
        if not self.guard or self.rechecking or self.camera["state"] == "disabled":
            return
        # 保留已落子的原坐标，丢弃点击前的帧和上一次修正坐标。
        self.check = None
        self.guard.pause()
        self.rechecking = True
        self.correcting = self.correction_failed = False
        self.recheck.config(state="disabled")
        self.prepare_send()
        self.status.config(text="正在重新定位棋子，请保持棋盘可见…", fg=TEAL)

    def monitor(self):
        if self.closing:
            return
        if self.guard is not None and self.camera["state"] != "disabled":
            if self.check is None:
                self.check = self.pool.submit(self.stream.read, True, self.active_mode)
            elif self.check.done():
                check, self.check = self.check, None
                try:
                    current, png = check.result()
                except (OSError, ValueError):
                    self.guard.pause()
                    if self.correcting:
                        self.retry.config(state="disabled")
                    self.notice.config(text="等待棋盘重新可见", bg=BG, fg=INK)
                else:
                    cells = self.guard.observe(current)
                    if self.rechecking and (cells or self.guard.stable >= 2):
                        self.rechecking = False
                        self.recheck.config(state="normal")
                        if not cells and not self.alarm:
                            self.status.config(text="已落棋子位置正常，无需恢复", fg=TEAL)
                            self.prepare_send(self.state)
                        elif cells and not self.guard.correction:
                            self.status.config(text="暂时无法确定唯一取子位置，继续检测", fg=INK)
                    if cells and not self.correcting:
                        self.warn("、".join(map(str, cells)))
                        if self.guard.correction:
                            self.send_correction(self.guard.correction)
                    elif self.alarm and self.guard.stable >= 2:
                        self.alarm = self.correcting = self.correction_failed = False
                        self.retry.config(state="disabled")
                        self.preview.config(text="")
                        self.status.config(text="已确认棋子归位，继续监测", fg=TEAL)
                        self.notice.config(text="监测中 · 保护已落棋子", bg=BG, fg=TEAL)
                    elif self.correction_failed:
                        self.retry.config(state="normal" if self.guard.correction else "disabled")
                        self.notice.config(text="修正发送失败 · 请检查串口和棋子位置", bg="#aa3026", fg="white")
                    elif self.correcting:
                        self.notice.config(text="修正中 · 等待确认棋子归位", bg="#aa3026", fg="white")
                    elif not self.alarm:
                        self.notice.config(text="监测中 · 保护已落棋子", bg=BG, fg=TEAL)
                        if self.guard.addition and not self.rechecking:
                            self.accept_placement(current, png)
        self.root.after(100 if self.check is not None else 350, self.monitor)

    def accept_placement(self, current, png):
        """只让一颗稳定、符合当前回合的新增棋子推进棋局。"""
        if self.state["result"] or self.closing:
            return
        piece = self.guard.addition
        move = self.state["next_move"]
        if move:
            if not self.sent or piece["cell"] != move["cell"] or piece["color"] != move["color"]:
                self.notice.config(text=f"等待机器在 {move['cell']} 号格落子", fg=INK)
                return
        elif not self.auto_reply.get():
            return
        elif piece["color"] == self.machine.get():
            self.notice.config(text="新增棋子颜色与玩家执棋颜色不符", fg="#a43723")
            return
        try:
            state = decide(current, self.machine.get())
        except ValueError as exc:
            self.notice.config(text=str(exc), fg="#a43723")
            return
        if not move and not state["result"] and not state["next_move"]:
            self.notice.config(text="等待识别机器备用棋子", fg=INK)
            return
        self.guard = BoardGuard(current, self.guard)
        self.sent = False
        self.display_frame(current, png, state)
        if move:
            self.notice.config(text=f"机器已落在 {piece['cell']} 号格，棋盘已更新", fg=TEAL)
        elif self.pending:
            self.send()

    def warn(self, numbers):
        if not self.alarm:
            self.root.bell()
        self.alarm = True
        self.prepare_send()
        self.notice.config(text=f"报警 · {numbers} 号格的棋子发生变化，等待定位",
                           bg="#aa3026", fg="white")

    def send_correction(self, command):
        # 一次异常只下发一次。确认归位前不重复驱动机械臂。
        self.correcting = True
        self.correction_failed = False
        self.retry.config(state="disabled")
        self.set_busy(True)
        self.show_command(command)
        self.status.config(text=f"正在修正棋子  {command[1]} → {command[2]}", fg=TEAL)
        self.task = self.pool.submit(send_uart, self.device.get().strip(), self.baud.get(), *command)
        self.root.after(50, self.finish_send)

    def show_command(self, command):
        number, pickup, target = command
        lines = []
        for step, point in enumerate((pickup, target)):
            x, y = point
            mx, my = machine_point(point)
            lines.append(f"{number} {step}  视觉 ({x},{y})  机械 ({mx},{my})")
        self.preview.config(text="\n".join(lines))

    def prepare_send(self, state=None):
        self.pending = None
        self.preview.config(text="")
        self.send_button.config(state="disabled")
        self.retry.config(state="disabled")
        if not state or not state["next_move"] or self.alarm or self.rechecking:
            return
        move = state["next_move"]
        number = (9 - state["board"].count(None) + len(state["placements"]) + 1
                  if self.manual else state["board"].count(move["color"]) + 1)

        self.pending = (number, move["pickup"], move["target"])
        self.show_command(self.pending)
        if self.camera["state"] != "disabled":
            (self.retry if self.sent else self.send_button).config(state="normal")

    def send(self, repeat=False):
        if repeat and self.correction_failed and self.guard and self.guard.correction:
            if self.camera["state"] != "disabled":
                self.send_correction(self.guard.correction)
            return
        if not self.pending or repeat != self.sent or self.alarm or self.camera["state"] == "disabled":
            return
        self.sent = True
        self.send_button.config(state="disabled")
        self.retry.config(state="disabled")
        self.set_busy(True)
        self.status.config(text="正在发送取子和落子坐标…", fg=TEAL)
        self.task = self.pool.submit(send_uart, self.device.get().strip(), self.baud.get(),
                                     *self.pending)
        self.root.after(50, self.finish_send)

    def finish_send(self):
        if not self.task.done():
            self.root.after(50, self.finish_send)
            return
        self.set_busy(False)
        try:
            self.task.result()
            if self.manual:
                self.mark_placement()
            else:
                message = "取子和落子坐标已发送"
                if self.correcting:
                    message = "修正坐标已发送，等待归位"
                elif self.guard:
                    message = f"已发送，等待机器在 {self.state['next_move']['cell']} 号格落子"
                self.status.config(text=message, fg=TEAL)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.correction_failed = self.correcting
            self.status.config(text=f"串口发送异常，请检查后重新发送。{exc}", fg="#a43723")
        if not self.alarm and self.pending:
            self.retry.config(state="normal")
        if self.closing:
            self.close()

    def close(self):
        if self.camera["state"] == "disabled":
            self.closing = True
            self.status.config(text="正在等待当前任务完成…")
            return
        if self.state is not None:
            try:
                save_state(self.state)
            except OSError as exc:
                messagebox.showerror("棋局保存失败", str(exc))
                self.closing = False
                return
        self.pool.submit(self.stream.close)
        self.pool.shutdown(wait=False)
        self.root.destroy()

    def display_frame(self, data, png, state):
        self.canvas.delete("all")
        self.table.delete(*self.table.get_children())
        self.show(data, png)
        self.data = data
        self.banner.pack_forget()
        if state["result"]:
            self.guard = None
            self.recheck.config(state="disabled")
            self.notice.config(text="本局结束，重新摆好棋子后拍照开始下一局", bg=BG, fg=TEAL)
        elif self.guard and state["turn"] != self.machine.get():
            state["status"] = self.wait_message()
        self.state = state
        state["board_mode"] = self.active_mode
        self.prepare_send(state)
        self.status.config(text=state["status"], fg=TEAL)
        if state["result"]:
            self.banner.config(text=f"游戏结束 · {state['result']}")
            self.banner.pack(before=self.table, fill="x", pady=(0, 10))
            if state["winning_cells"]:
                positions = {p["cell"]: (p["x"], p["y"]) for p in state["pieces"]}
                coords = [v * self.scale for cell in state["winning_cells"] for v in positions[cell]]
                self.canvas.create_line(*coords, fill="#ffac24", width=3*self.scale,
                                        capstyle="round", tags="move")
            return
        move = state["next_move"]
        if move:
            for key, color in (("pickup", "#ffe050"), ("target", "#0053ce")):
                x, y = move[key]
                s = self.scale
                self.canvas.create_oval((x-12)*s, (y-12)*s, (x+12)*s, (y+12)*s,
                                        outline=color, width=3, tags="move")
            x, y = move["target"]
            self.canvas.create_text(x*s, y*s, text=str(move["cell"]), fill="#003c96",
                                    font=("", 12, "bold"), tags="move")

    def select_placement(self, event):
        if not self.manual or self.data is None or self.camera["state"] == "disabled":
            return
        s = self.scale
        x, y = event.x / s, event.y / s
        moves = self.state["placements"]
        for p in self.data["pieces"]:
            if p["cell"] or (p["x"]-x)**2 + (p["y"]-y)**2 > 12**2:
                continue
            pickup = (p["x"], p["y"])
            if any(m["pickup"] == pickup for m in moves):
                self.status.config(text="这颗棋子已发送，请选择另一颗", fg=INK)
                return
            self.selected = p
            self.sent = False
            self.state["next_move"] = None
            self.prepare_send()
            self.canvas.delete("move")
            px, py = pickup
            self.canvas.create_oval((px-12)*s, (py-12)*s, (px+12)*s, (py+12)*s,
                                    outline="#ffe050", width=3, tags="move")
            self.status.config(text=f"已选{NAMES[p['color']]}棋 {pickup}，点击空格即发送", fg=TEAL)
            return
        cell = clicked_cell(self.data["corners"], x, y)
        if not cell or self.selected is None:
            return
        self.canvas.delete("destination")
        self.prepare_send()
        self.state["next_move"] = None
        if self.state["board"][cell-1] or any(m["cell"] == cell for m in moves):
            self.status.config(text=f"{cell} 号格已占用，请选择空格", fg="#a43723")
            return
        p = self.selected
        target = cell_center(self.data["corners"], cell)
        self.state["next_move"] = dict(color=p["color"], pickup=(p["x"], p["y"]),
                                       target=target, cell=cell)
        tx, ty = target
        self.canvas.create_oval((tx-12)*s, (ty-12)*s, (tx+12)*s, (ty+12)*s,
                                outline="#0053ce", width=3, tags=("move", "destination"))
        self.prepare_send(self.state)
        self.send()

    def mark_placement(self):
        move = self.state["next_move"]
        if move is not None:  # 重新发送同一步时不重复计数
            self.state["placements"].append(move)
            self.state["next_move"] = self.selected = None
            self.canvas.delete("move")
            s = self.scale
            x, y = move["pickup"]
            self.canvas.create_line((x-9)*s, (y-9)*s, (x+9)*s, (y+9)*s,
                                    fill="#e24626", width=3)
            x, y = move["target"]
            self.canvas.create_oval((x-10)*s, (y-10)*s, (x+10)*s, (y+10)*s,
                                    fill=move["color"], outline="#ffe050", width=2)
        count = len(self.state["placements"])
        self.status.config(text=f"本次已发送 {count} 步，可继续选子或重新拍照核对", fg=TEAL)

    def choose(self):
        path = filedialog.askopenfilename(title="选择包含整张 A4 纸的棋盘原图",
                                         initialdir=ROOT / "build",
                                         filetypes=[("图片", "*.jpg *.jpeg *.png *.bmp"), ("全部", "*")])
        if path:
            self.start(path)

    def start(self, source=None):
        self.live = source is None
        self.rechecking = False
        self.check = None
        self.send_button.config(state="disabled")
        self.retry.config(state="disabled")
        self.set_busy(True)
        self.status.config(text="正在读取画面并定位棋子…", fg=TEAL)
        if self.live:
            self.task = self.pool.submit(self.stream.read, True, self.active_mode)
        else:
            self.task = self.pool.submit(scan, source, self.active_mode)
        self.root.after(80, self.finish)

    def finish(self):
        if not self.task.done():
            self.root.after(80, self.finish)
            return
        self.set_busy(False)
        try:
            data, png = self.task.result()
            state = decide(data, self.machine.get())
            if (self.live and self.guard and self.sent and self.pending and not self.alarm
                    and self.state["board"] == state["board"]):
                self.retry.config(state="normal")
                self.status.config(text="尚未检测到落子，需要重发请点「重新发送」", fg=INK)
                if self.closing:
                    self.close()
                return
            self.check = None
            self.selected = None
            self.guard = BoardGuard(data, self.guard) if self.live and not self.manual else None
            self.recheck.config(state="normal" if self.guard else "disabled")
            self.alarm = self.sent = self.correcting = self.correction_failed = False
            self.notice.config(text="先选盘外棋子，点击空格即自动发送 · 可重新发送本步" if self.manual else
                               "监测中 · 保护已落棋子" if self.live else "图片预览 · 未开启摄像头监测",
                               bg=BG, fg=TEAL)
            self.display_frame(data, png, state)
            if self.live and not self.manual and self.pending and not self.closing:
                self.send()
        except Exception as exc:
            message = "摄像头或识别程序超时" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
            self.status.config(text=message, fg="#a43723")
        if self.closing:
            self.close()

    def show(self, data, png):
        s = self.scale
        self.board_image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
        self.draw_photo()
        if self.manual:
            occupied = {p["cell"] for p in data["pieces"]}
            for cell in range(1, 10):
                if cell not in occupied:
                    x, y = cell_center(data["corners"], cell)
                    self.canvas.create_text(x*s, y*s, text=str(cell), fill=INK,
                                            font=("", 10 if s == 1 else 14, "bold"))
        counts = {"black": 0, "white": 0}
        pieces = sorted(data["pieces"], key=lambda p: (p["cell"] or 10, p["color"], p["x"]))
        inside = sum(bool(p["cell"]) for p in pieces)
        self.summary.config(text=f"盘内  {inside}  颗      未落子  {len(pieces)-inside}  颗")
        for p in pieces:
            color, cell, x, y = (p[k] for k in ("color", "cell", "x", "y"))
            counts[color] += 1
            name = ("黑" if color == "black" else "白") + str(counts[color])
            self.table.insert("", "end", values=(name, f"{cell} 号格" if cell else "盘外", x, y),
                              tags=("inside",) if cell else ())
            self.canvas.create_text(x*s, y*s, text=str(counts[color]),
                                    fill="white" if color == "black" else INK,
                                    font=("", 9 if s == 1 else 12, "bold"))


if __name__ == "__main__":
    if not os.environ.get("DISPLAY") and Path("/tmp/.X11-unix/X0").exists():
        os.environ["DISPLAY"] = ":0"
    window = tk.Tk()
    App(window)
    window.mainloop()
