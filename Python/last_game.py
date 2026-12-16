# 关闭窗口时记录的最后一次有效棋局，坐标单位为 px。
machine = 'black'
board = ['black', 'black', 'white', None, 'black', None, 'white', 'black', 'white']
reserve = {'black': [(148, 71)], 'white': [(75, 220), (106, 220)]}
pieces = [{'cell': 1, 'color': 'black', 'x': 75, 'y': 106},
 {'cell': 8, 'color': 'black', 'x': 107, 'y': 176},
 {'cell': 5, 'color': 'black', 'x': 107, 'y': 146},
 {'cell': 2, 'color': 'black', 'x': 108, 'y': 108},
 {'cell': 0, 'color': 'black', 'x': 148, 'y': 71},
 {'cell': 0, 'color': 'white', 'x': 75, 'y': 220},
 {'cell': 7, 'color': 'white', 'x': 77, 'y': 176},
 {'cell': 0, 'color': 'white', 'x': 106, 'y': 220},
 {'cell': 3, 'color': 'white', 'x': 140, 'y': 110},
 {'cell': 9, 'color': 'white', 'x': 141, 'y': 175}]
corners = [[61, 95], [157, 98], [156, 195], [59, 194]]
coordinate_system = 'warped_px'
next_move = None
result = '机器胜'
winning_cells = [2, 5, 8]
status = '黑棋连成三子，格号 2、5、8'
board_mode = 'green'
