"""창 프로그램을 가짜 뷰어로 처음부터 끝까지 돌려 본다: python tests/test_gui.py"""
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

import page_capture_gui as gui  # noqa: E402
import pyautogui  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

core = gui.core
tmp = Path(tempfile.mkdtemp())
gui.HOME, gui.SETTINGS = tmp, tmp / "settings.json"
answers, dialogs = [], []
gui.messagebox.askyesnocancel = lambda *a: (dialogs.append(a), answers.pop(0))[1]
gui.messagebox.askyesno = lambda *a: (dialogs.append(a), True)[1]

TOTAL = 14
viewer = None


def open_viewer():
    global viewer
    if viewer:
        viewer.kill()
    viewer = subprocess.Popen([sys.executable, str(HERE / "fake_viewer.py"), str(TOTAL)]
                              + ([] if core.WINDOWS else ["focus"]))
    time.sleep(2)


def pump(app, until, limit=60):
    end = time.time() + limit
    while not until():
        assert time.time() < end, f"시간 초과: {app.status.get()}"
        app.root.update()
        time.sleep(0.02)


def mouse(steps):
    threading.Thread(target=steps, daemon=True).start()


def check_pages(app, expected):
    pages = core.saved_pages(app.folder)
    images = [Image.open(p).convert("L") for p in pages]
    same = [i for i, (a, b) in enumerate(zip(images, images[1:])) if ImageChops.difference(a, b).getbbox() is None]
    assert len(pages) == expected and not same, (len(pages), expected, same, app.status.get())


open_viewer()
root = tk.Tk()
app = gui.App(root)
app.base = tmp
root.geometry("+500+10")
root.update()
assert app.test_btn["state"] == "disabled"


def drag():
    time.sleep(2)
    pyautogui.moveTo(24, 24)
    pyautogui.mouseDown()
    pyautogui.moveTo(200, 200, 0.2)
    pyautogui.moveTo(456, 536, 0.2)
    pyautogui.mouseUp()


mouse(drag)
app.region_btn.invoke()
assert app.region and abs(app.region["width"] - 432) < 4, app.region
assert app.test_btn["state"] == "normal"
print("영역 지정 OK", app.region)
if len(sys.argv) > 1:  # README에 넣을 화면 그림 저장
    app.folder_text.set(r"저장 위치: C:\Users\me\page-capture\내 책.pdf")
    root.update()
    time.sleep(0.3)
    root.update()
    x, y = root.winfo_rootx(), root.winfo_rooty()
    with core.MSS() as sct:
        s = sct.grab({"left": x, "top": y, "width": root.winfo_width(), "height": root.winfo_height()})
    Image.frombytes("RGB", s.size, s.rgb).save(sys.argv[1])

app.test_btn.invoke()
pump(app, lambda: not app.running)
check_pages(app, 5)
assert app.pdf.exists() and app.open_btn["state"] == "normal"
print("5장 시험 OK")

core.saved_pages(app.folder)[2].unlink()  # 사용자가 중간 이미지를 지운 경우
answers.append(True)
app.full_btn.invoke()
pump(app, lambda: len(core.saved_pages(app.folder)) >= 7)
app.mini and core.stop_requested.set()
pump(app, lambda: not app.running)
assert "멈췄어요" in app.status.get(), app.status.get()
print("멈추기 OK", len(core.saved_pages(app.folder)))

answers.append(True)
app.full_btn.invoke()
pump(app, lambda: not app.running, 90)
check_pages(app, TOTAL - 1)
assert "다 됐어요" in app.status.get()
print("이어서 끝까지 OK")

app.pdf.unlink()
app.pdf_btn.invoke()
pump(app, lambda: not app.running)
assert app.pdf.exists()
print("이미지 → PDF OK")

open_viewer()
app.method.set("화면의 '다음' 버튼 클릭")
app.refresh()
mouse(lambda: (time.sleep(2), pyautogui.click(240, 400)))
app.spot_btn.invoke()
assert app.spot, "클릭 위치가 지정되지 않음"
answers.append(False)  # 지우고 처음부터
app.test_btn.invoke()
pump(app, lambda: not app.running)
check_pages(app, 5)
print("클릭으로 넘기기, 처음부터 OK")

app.clear_btn.invoke()
assert not core.saved_pages(app.folder)
app.save_settings()
assert gui.json.loads(gui.SETTINGS.read_text(encoding="utf-8"))["region"] == app.region
viewer.kill()
root.destroy()
print("전부 통과")
