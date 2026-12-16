"""摄像头进程由同一个后台工作线程串行访问。"""
import json
import os
import select
import subprocess
import tempfile
from math import dist
from pathlib import Path
from time import monotonic


def on_board(frame):
    return {p["cell"]: p for p in frame["pieces"] if 1 <= p["cell"] <= 9}


def same_piece(p, q):
    # 仅比较同一格，允许 5 px 的定位抖动。
    return (q is not None and p["color"] == q["color"]
            and dist((p["x"], p["y"]), (q["x"], q["y"])) <= 5)


class BoardGuard:
    """保护已确认棋子，将稳定的新落子交给对弈逻辑校验。"""
    def __init__(self, frame, previous_guard=None):
        self.locked = on_board(frame)
        self.reserve = [p for p in frame["pieces"] if not p["cell"]]
        self.numbers = {}
        # 跨拍照保留同格同色的编号。首次看到中局时，按格号给同色棋子编号。
        if previous_guard:
            for cell, p in self.locked.items():
                if same_piece(p, previous_guard.locked.get(cell)):
                    self.numbers[cell] = previous_guard.numbers[cell]
        for cell in sorted(self.locked):
            self.assign_number(cell)
        self.pause()

    def assign_number(self, cell):
        if cell not in self.numbers:
            color = self.locked[cell]["color"]
            used = {n for c, n in self.numbers.items() if self.locked[c]["color"] == color}
            self.numbers[cell] = next(n for n in range(1, 10) if n not in used)

    def pause(self):
        self.previous = {}
        self.suspect = set()
        self.candidate = self.correction = None
        self.stable = 0
        self.addition = None

    def observe(self, frame):
        current = on_board(frame)
        self.addition = None
        changed = {cell for cell, p in self.locked.items()
                   if not same_piece(p, current.get(cell))}
        confirmed = changed & self.suspect
        self.suspect = changed
        self.correction = None
        self.stable = 0 if changed else self.stable + 1
        if changed:
            # 异常期间冻结原棋局，不能把被移走的棋子当成正常新增落子。
            source = self.find_source(frame, changed)
            if source and self.candidate and changed == confirmed:
                cell = next(iter(changed))
                if source["cell"] == self.candidate["cell"] and same_piece(source, self.candidate):
                    original = self.locked[cell]
                    self.correction = (self.numbers[cell], (source["x"], source["y"]),
                                       (original["x"], original["y"]))
            self.candidate = source
            self.previous = {}
        else:
            self.candidate = None
            added = current.keys() - self.locked.keys()
            if len(added) == 1 and len(current) == sum(bool(p["cell"]) for p in frame["pieces"]):
                cell = next(iter(added))
                if (current.keys() == self.previous.keys()
                        and same_piece(current[cell], self.previous.get(cell))):
                    self.addition = current[cell]
            self.previous = current
            self.reserve = [p for p in frame["pieces"] if not p["cell"]]
        return sorted(confirmed)

    def find_source(self, frame, changed):
        if len(changed) != 1:
            return None
        cell = next(iter(changed))
        original = self.locked[cell]
        # 排除其余已落子和原有备用棋子，只接受一个同色、可定位的新增位置。
        remaining = frame["pieces"].copy()
        for old in [p for c, p in self.locked.items() if c != cell] + self.reserve:
            match = next((p for p in remaining if p["cell"] == old["cell"]
                          and same_piece(old, p)), None)
            if match is None:
                return None
            remaining.remove(match)
        if len(remaining) != 1 or remaining[0]["color"] != original["color"]:
            return None
        source = remaining[0]
        if source["cell"] in self.locked and source["cell"] != cell:
            return None
        return source


class Camera:
    def __init__(self, program, origin=False):
        self.program = program
        self.origin = origin
        self.process = None
        self.directory = None

    def close(self):
        if self.process is not None:
            proc, self.process = self.process, None
            proc.stdin.close()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()
        if self.directory is not None:
            self.directory.cleanup()
            self.directory = None

    def start(self):
        if self.process is not None and self.process.poll() is not None:
            self.close()
        if self.process is None:
            self.directory = tempfile.TemporaryDirectory()
            args = [str(self.program), "--watch"]
            if self.origin:
                args.append("--origin")
            # Python cv2 自带的 Qt 插件与系统 OpenCV 所用的 Qt 不兼容。
            env = os.environ.copy()
            for key in ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_FONTDIR"):
                if "/cv2/" in env.get(key, ""):
                    env.pop(key)
            self.process = subprocess.Popen(
                args, cwd=self.directory.name, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, bufsize=0, env=env)

    def show_origin(self):
        self.start()
        self.process.stdin.write(b"origin\n")

    def read(self, preview=False, mode="green"):
        try:
            self.start()
            proc = self.process
            proc.stdin.write(b"blue\n" if mode == "blue" else b"green\n")
            deadline = monotonic() + 10
            while True:
                if not select.select([proc.stdout], [], [], max(0, deadline-monotonic()))[0]:
                    raise TimeoutError("摄像头响应超时")
                line = proc.stdout.readline()
                if not line:
                    raise OSError("摄像头连接中断")
                if line.strip() == b"SCAN_FAILED":
                    raise ValueError("未识别到棋盘")
                if line.strip() == b"SCAN_OK":
                    break
            folder = Path(self.directory.name)
            data = json.loads((folder / "positions.json").read_text())
            return data, (folder / "warped.png").read_bytes() if preview else None
        except OSError:
            self.close()
            raise
