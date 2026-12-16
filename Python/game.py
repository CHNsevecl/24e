"""黑先白后，格号从左上到右下为 1～9。"""
from functools import lru_cache
from math import dist

import cv2
import numpy as np

LINES = ((0,1,2), (3,4,5), (6,7,8), (0,3,6), (1,4,7), (2,5,8), (0,4,8), (2,4,6))
ORDER = (4, 0, 2, 6, 8, 1, 3, 5, 7)
NAMES = {"black": "黑", "white": "白"}


def wins(board, side):
    return any(board[a] == board[b] == board[c] == side for a, b, c in LINES)


def place(board, pos, side):
    return board[:pos] + (side,) + board[pos+1:]


@lru_cache(maxsize=6000)
def minimax(board, side):
    """分数从当前方看，优先尽快获胜，必败时尽量延后。"""
    other = "white" if side == "black" else "black"
    if wins(board, other):
        return -1 - board.count(None), None
    if None not in board:
        return 0, None
    best, move = -11, None
    for pos in ORDER:
        if board[pos] is None:
            score = -minimax(place(board, pos, side), other)[0]
            if score > best:
                best, move = score, pos
    return best, move


def grid_matrix(corners):
    return cv2.getPerspectiveTransform(
        np.float32([[0,0], [3,0], [3,3], [0,3]]), np.float32(corners))


def cell_center(corners, cell):
    row, col = divmod(cell - 1, 3)
    center = np.float32([[[col + 0.5, row + 0.5]]])
    point = cv2.perspectiveTransform(center, grid_matrix(corners))[0, 0]
    return tuple(map(round, point.tolist()))


def clicked_cell(corners, x, y):
    inverse = np.linalg.inv(grid_matrix(corners))
    col, row = cv2.perspectiveTransform(np.float32([[[x, y]]]), inverse)[0, 0]
    if 0 <= row < 3 and 0 <= col < 3:
        return 1 + 3 * int(row) + int(col)
    return None


def decide(data, machine):
    board = [None] * 9
    reserve = {"black": [], "white": []}
    for p in data["pieces"]:
        cell = p["cell"]
        if cell == 0:
            reserve[p["color"]].append((p["x"], p["y"]))
        elif 1 <= cell <= 9 and board[cell-1] is None:
            board[cell-1] = p["color"]
        else:
            raise ValueError("格号冲突，请重新拍照")
    state = dict(machine=machine, board=board, reserve=reserve, pieces=data["pieces"],
                 corners=data["corners"], coordinate_system=data["coordinate_system"],
                 next_move=None, result=None, winning_cells=[])
    if machine == "manual":
        state.update(status="点击盘外棋子，再点击要放置的空格", placements=[])
        return state
    b, w = board.count("black"), board.count("white")
    black_win, white_win = wins(board, "black"), wins(board, "white")
    if b-w not in (0, 1) or (black_win and b == w) or (white_win and b != w):
        raise ValueError("棋局不符合黑先白后规则，请检查识别结果")
    turn = "black" if b == w else "white"
    state["turn"] = turn if not (black_win or white_win or None not in board) else None
    if black_win or white_win:
        winner = "black" if black_win else "white"
        state["result"] = "机器胜" if winner == machine else "玩家胜"
        line = next(line for line in LINES if all(board[i] == winner for i in line))
        state["winning_cells"] = [i + 1 for i in line]
        message = f"{NAMES[winner]}棋连成三子，格号 " + "、".join(map(str, state["winning_cells"]))
    elif None not in board:
        state["result"] = "和棋"
        message = "棋盘已满，双方均未连成三子"
    elif turn != machine:
        message = f"等待对手落{NAMES[turn]}棋，随后重新拍照"
    elif not reserve[machine]:
        message = "没有识别到机器的备用棋子"
    else:
        _, pos = minimax(tuple(board), machine)
        # 将格子中心按 C++ 使用的同一组有序角点映射回 A4 图。
        target = cell_center(data["corners"], pos+1)
        pickup = min(reserve[machine], key=lambda p: dist(p, target))
        state["next_move"] = dict(color=machine, cell=pos+1, pickup=pickup, target=target)
        message = f"落在 {pos+1} 号格    取子 {pickup} → 落子 {target}"
    state["status"] = message
    return state
