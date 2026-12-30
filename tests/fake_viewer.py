"""테스트용 가짜 전자책 뷰어. 오른쪽 방향키를 누르거나 클릭하면 다음 페이지로 넘어간다."""
import random
import sys
import tkinter as tk

TOTAL = int(sys.argv[1])
root = tk.Tk()
root.overrideredirect(True)
root.geometry("440x520+20+20")
canvas = tk.Canvas(root, bg="white", highlightthickness=0)
canvas.pack(fill="both", expand=True)
page = 1


def draw(half=False):
    canvas.delete("all")
    rnd = random.Random(page)
    for i in range(8 if half else 16):
        line = " ".join(str(rnd.randint(100, 99999)) for _ in range(9))
        canvas.create_text(24, 30 + i * 28, anchor="w", text=line, fill="#222")
    canvas.create_text(220, 500, text=str(page))


def turn(_=None):
    global page
    if page < TOTAL:
        page += 1
        root.after(60, lambda: (draw(True), root.after(80, draw)))  # 늦게 뜨는 화면 흉내


root.bind("<Right>", turn)
root.bind("<Button-1>", turn)
if len(sys.argv) > 2:  # 창 관리자가 없는 리눅스 테스트에서는 스스로 포커스를 잡는다
    def focus():
        root.focus_force()
        root.after(200, focus)
    root.after(200, focus)
draw()
root.mainloop()
