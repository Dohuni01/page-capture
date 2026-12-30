"""화면에 띄운 문서를 자동으로 넘기며 캡처해서 PDF 하나로 묶는 스크립트 (Windows용)

준비:   py -m pip install -r requirements.txt
테스트: py page_capture.py --pages 5
전체:   py page_capture.py
PDF만:  py page_capture.py --pdf-only

중단: ESC를 1초 정도 누르기. 다시 실행하면 마지막으로 저장한 페이지부터 이어서 한다.
"""

import argparse
import io
import json
import sys
import threading
import time
from pathlib import Path

import img2pdf
import mss
from PIL import Image, ImageChops

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import ctypes

    # 화면 배율(125%, 150% 등)이 켜져 있어도 캡처 좌표가 어긋나지 않게 한다.
    # pyautogui, tkinter보다 먼저 호출해야 한다.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()

import pyautogui  # noqa: E402

MSS = getattr(mss, "MSS", None) or mss.mss  # mss 버전에 따라 이름이 다르다

CHANGED_RATIO = 0.0002  # 이 비율보다 많은 픽셀이 바뀌면 "다른 화면"으로 본다
POLL = 0.15  # 화면을 다시 확인하는 간격(초)


stop_requested = threading.Event()  # 창 프로그램의 "멈추기" 버튼이 켠다


class Stopped(Exception):
    """사용자가 멈추기를 요청했다 (ESC 또는 버튼)."""


def check_stop():
    if stop_requested.is_set():
        raise Stopped
    if WINDOWS and ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8001:
        raise Stopped


def wait(seconds):
    end = time.time() + seconds
    while True:
        check_stop()
        left = end - time.time()
        if left <= 0:
            return
        time.sleep(min(left, 0.05))


def is_different(a, b):
    if a.size != b.size:
        return True
    hist = ImageChops.difference(a.convert("L"), b.convert("L")).histogram()
    return sum(hist[17:]) / (a.width * a.height) > CHANGED_RATIO


def is_single_color(img):
    low, high = img.convert("L").getextrema()
    return high - low < 8


def _overlay(parent, message, pick):
    """주 모니터 화면을 통째로 띄우고 pick(canvas, finish)이 고른 값을 돌려준다."""
    import tkinter as tk

    from PIL import ImageTk

    with MSS() as sct:
        mon = sct.monitors[1]
        shot = sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.rgb)

    win = tk.Toplevel(parent) if parent else tk.Tk()
    win.overrideredirect(True)
    win.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
    win.attributes("-topmost", True)
    canvas = tk.Canvas(win, cursor="cross", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    photo = ImageTk.PhotoImage(img, master=win)
    canvas.create_image(0, 0, image=photo, anchor="nw")
    text = canvas.create_text(20, 28, anchor="w", fill="white", font=("Malgun Gothic", 14, "bold"),
                              text=message + "  (ESC: 취소)")
    x0, y0, x1, y1 = canvas.bbox(text)
    canvas.create_rectangle(x0 - 20, y0 - 14, x1 + 16, y1 + 14, fill="#1B2559", outline="")
    canvas.tag_raise(text)
    result = []

    def finish(value):
        result.append(value)
        win.destroy()

    pick(canvas, finish)
    win.bind("<Escape>", lambda e: win.destroy())
    win.focus_force()
    win.wait_window()
    return (result[0], mon) if result else (None, mon)


def select_region(parent=None):
    """드래그로 페이지 영역을 고르게 한다. 취소하면 None."""

    def pick(canvas, finish):
        state = {"start": None, "rect": None}

        def press(e):
            state["start"] = (e.x, e.y)
            state["rect"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=3)

        def drag(e):
            if state["start"]:
                canvas.coords(state["rect"], *state["start"], e.x, e.y)

        def release(e):
            if not state["start"]:
                return
            left, right = sorted((state["start"][0], e.x))
            top, bottom = sorted((state["start"][1], e.y))
            if right - left > 50 and bottom - top > 50:
                finish((left, top, right - left, bottom - top))
            else:
                canvas.delete(state["rect"])
                state["start"] = None

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", release)

    box, mon = _overlay(parent, "책 페이지 부분만 드래그하세요", pick)
    if not box:
        return None
    left, top, width, height = box
    return {"left": mon["left"] + left, "top": mon["top"] + top, "width": width, "height": height}


def select_point(parent=None):
    """클릭으로 '다음 페이지' 위치를 고르게 한다. 취소하면 None."""

    def pick(canvas, finish):
        canvas.bind("<ButtonRelease-1>", lambda e: finish((e.x, e.y)))

    point, mon = _overlay(parent, "'다음 페이지' 버튼을 클릭하세요", pick)
    return (mon["left"] + point[0], mon["top"] + point[1]) if point else None


def wait_for_page(grab, previous, timeout):
    """이전 페이지와 다르면서 움직임이 멈춘 화면을 돌려준다. 안 바뀌면 None."""
    end = time.time() + timeout
    last = grab()
    changed = False
    while time.time() < end:
        wait(POLL)
        now = grab()
        settled = not is_different(now, last)
        last = now
        if is_different(now, previous):
            changed = True
            if settled:
                return now
    # 계속 움직이는 화면(동영상 등)이면 마지막 화면이라도 저장한다
    return last if changed and is_different(last, previous) else None


def saved_pages(folder):
    return sorted(folder.glob("page_*.png"))


def print_progress(count):
    print(f"\r{count}장 저장", end="", flush=True)


def capture(folder, grab, turn, max_pages, timeout, on_save=print_progress):
    pages = saved_pages(folder)
    count = len(pages)
    # 중간 이미지를 지운 뒤 이어서 해도 남은 파일을 덮어쓰지 않게, 마지막 번호 다음부터 매긴다
    number = int(pages[-1].stem.split("_")[1]) if pages else 0
    if max_pages and count >= max_pages:
        print(f"이미 {count}장이 저장되어 있습니다.")
        return "limit"

    current = grab()
    if is_single_color(current):
        return "blank"

    def save(img):
        nonlocal count, number
        count += 1
        number += 1
        part = folder / "saving.tmp"
        img.save(part, format="PNG")
        part.replace(folder / f"page_{number:04d}.png")
        on_save(count)

    # 이어서 할 때 화면이 마지막 저장본과 같으면 중복 저장하지 않는다
    if pages:
        with Image.open(pages[-1]) as img:
            previous = img.convert("RGB")
        if previous.size != current.size or is_different(current, previous):
            save(current)
    else:
        save(current)

    misses = 0
    while not (max_pages and count >= max_pages):
        turn()
        page = wait_for_page(grab, current, timeout)
        if page is None:
            misses += 1
            if misses == 3:
                return "end"
            continue
        misses = 0
        current = page
        save(page)
    return "limit"


def page_bytes(path):
    """PNG와 JPEG 중 작은 쪽을 쓴다 (글자 페이지는 PNG, 사진 페이지는 JPEG가 작다)."""
    png = path.read_bytes()
    with Image.open(path) as img:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=92, subsampling=0)
    return min(png, buf.getvalue(), key=len)


def make_pdf(folder, out):
    pages = saved_pages(folder)
    if not pages:
        print("저장된 페이지가 없습니다.")
        return
    print(f"{len(pages)}장을 PDF로 묶는 중...")
    # 화면 크기가 제각각이어도 굿노트에서 폭이 같게 보이도록 A4 폭에 맞춘다
    width = img2pdf.mm_to_pt(210)

    def layout(w, h, dpi):
        height = width * h / w
        return width, height, width, height

    # 다 만든 뒤에 바꿔치기해서, 중간에 실패해도 예전 PDF가 깨지지 않게 한다
    part = folder / "pdf.tmp"
    with open(part, "wb") as f:
        img2pdf.convert([page_bytes(p) for p in pages], layout_fun=layout, outputstream=f)
    part.replace(out)
    print(f"완성: {out.resolve()} ({out.stat().st_size / 1024 / 1024:.0f}MB)")


def main():
    ap = argparse.ArgumentParser(description="화면 자동 캡처 → PDF")
    ap.add_argument("--name", default="output", help="폴더와 PDF 이름 (기본: output)")
    ap.add_argument("--pages", type=int, default=0, help="총 몇 장까지 저장할지 (기본: 끝까지)")
    ap.add_argument("--key", default="right", help="다음 페이지 키: right, pagedown, space 등")
    ap.add_argument("--click", action="store_true", help="키 대신 마우스 클릭으로 넘기기")
    ap.add_argument("--timeout", type=float, default=5, help="페이지가 바뀌기를 기다리는 최대 시간(초)")
    ap.add_argument("--pdf-only", action="store_true", help="캡처 없이 PDF만 다시 만들기")
    args = ap.parse_args()
    if args.key not in pyautogui.KEYBOARD_KEYS:
        ap.error(f"모르는 키 이름입니다: {args.key}")

    folder = Path(args.name)
    out = Path(f"{args.name}.pdf")
    if args.pdf_only:
        make_pdf(folder, out)
        return

    folder.mkdir(parents=True, exist_ok=True)
    region_file = folder / "region.json"
    if region_file.exists() and saved_pages(folder):
        region = json.loads(region_file.read_text())
        print(f"{len(saved_pages(folder))}장까지 저장된 작업을 이어서 합니다. "
              "뷰어 창 위치를 바꾸지 말고, 마지막으로 저장된 페이지를 펼쳐 두세요.")
    else:
        input("뷰어에 문서 첫 페이지를 띄우고, 이 창이 문서를 가리지 않게 옮긴 뒤 Enter를 누르세요.")
        time.sleep(0.5)
        region = select_region()
        if not region:
            print("취소했습니다.")
            return
        region_file.write_text(json.dumps(region))

    if args.click:
        print("5초 안에 마우스를 '다음 페이지' 위치에 올려 두세요.")
    else:
        print("5초 안에 뷰어 창을 한 번 클릭하세요. (페이지가 넘어가지 않는 곳, 예: 제목 표시줄)")
    result = "stopped"
    try:
        check_stop()  # 예전에 눌렀던 ESC 기록을 비운다
    except Stopped:
        pass
    try:
        for left in range(5, 0, -1):
            print(f"\r시작까지 {left}초 ", end="", flush=True)
            wait(1)
        print()
        spot = pyautogui.position()

        def turn():
            if args.click:
                pyautogui.click(spot)
            else:
                pyautogui.press(args.key)

        with MSS() as sct:
            def grab():
                shot = sct.grab(region)
                return Image.frombytes("RGB", shot.size, shot.rgb)

            result = capture(folder, grab, turn, args.pages, args.timeout)
    except (Stopped, KeyboardInterrupt, pyautogui.FailSafeException):
        pass
    print()

    if result == "blank":
        print("캡처한 화면이 한 가지 색뿐입니다. 뷰어가 캡처를 막고 있거나 "
              "영역을 잘못 골랐거나 빈 페이지입니다. 진행하지 않고 멈췄습니다.")
        if not saved_pages(folder):
            region_file.unlink(missing_ok=True)
        return
    if result == "stopped":
        print("중단했습니다. 같은 명령으로 다시 실행하면 이어서 합니다.")
        return
    if result == "end":
        print("페이지가 더 이상 바뀌지 않아 끝으로 판단했습니다.")
    make_pdf(folder, out)


if __name__ == "__main__":
    main()
