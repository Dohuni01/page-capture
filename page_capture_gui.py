"""page-capture 창 프로그램: 버튼만 눌러서 캡처하고 PDF로 만든다.

실행: py page_capture_gui.py   (또는 page-capture.exe 더블클릭)
"""

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# exe로 실행하면 콘솔이 없어서 stdout이 None이다. print가 있는 코드가 죽지 않게 한다.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import pyautogui  # noqa: E402
from PIL import Image, ImageTk  # noqa: E402

import page_capture as core  # noqa: E402

NAVY, NAVY_DARK, YELLOW = "#1B2559", "#121A42", "#FFE45C"
INK, MUTED, LINE, BG, SOFT = "#1F2433", "#5B6275", "#D9DDEA", "#FFFFFF", "#EEF0F8"
FONT = "Malgun Gothic" if core.WINDOWS else "Noto Sans CJK KR"

METHODS = {
    "오른쪽 방향키 →": "right",
    "Page Down 키": "pagedown",
    "스페이스바": "space",
    "화면의 '다음' 버튼 클릭": "click",
}
HOME = Path.home() / "page-capture"
SETTINGS = HOME / "settings.json"
TEST_PAGES = 5


def resource(name):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / name


def activate_window_at(x, y):
    """(x, y)에 있는 창을 맨 앞으로 가져온다. 키 입력이 뷰어로 가게 하려는 것."""
    if not core.WINDOWS:
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    hwnd = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(int(x), int(y))), 2)
    if not hwnd:
        return False
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.3)
    return user32.GetForegroundWindow() == hwnd


def open_path(path):
    if core.WINDOWS:
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", str(path)])


class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.running = False
        self.region = None
        self.spot = None
        self.base = HOME
        self.mini = None
        self.preview_photo = None

        self.name = tk.StringVar(value="내 책")
        self.method = tk.StringVar(value=next(iter(METHODS)))
        self.status = tk.StringVar()
        self.saved = tk.StringVar()
        self.region_text = tk.StringVar()
        self.spot_text = tk.StringVar()
        self.folder_text = tk.StringVar()

        self.load_settings()
        self.build()
        self.name.trace_add("write", lambda *_: self.refresh())
        self.refresh()
        self.say("2번에서 캡처할 영역을 지정하세요." if not self.region else "준비됐어요. 책을 띄우고 시작하세요.")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)

    # ---------- 화면 ----------

    def build(self):
        r = self.root
        r.title("page-capture")
        r.configure(bg=BG)
        r.resizable(False, False)
        self.scale = r.winfo_fpixels("1i") / 96
        if core.WINDOWS and resource("icon.ico").exists():
            r.iconbitmap(default=str(resource("icon.ico")))

        head = tk.Frame(r, bg=NAVY, padx=22, pady=14)
        head.pack(fill="x")
        tk.Label(head, text="page-capture", bg=NAVY, fg="white", font=(FONT, 15, "bold")).pack(anchor="w")
        tk.Label(head, text="책을 자동으로 넘기며 캡처해서 PDF로 만들어요", bg=NAVY, fg="#C3CAE6",
                 font=(FONT, 10)).pack(anchor="w")

        body = tk.Frame(r, bg=BG, padx=22, pady=6)
        body.pack(fill="both")
        # 높이 768px 노트북에서도 잘리지 않게 두 칸으로 나눈다: 왼쪽은 준비, 오른쪽은 실행
        prepare = tk.Frame(body, bg=BG)
        prepare.pack(side="left", fill="y", anchor="n")
        tk.Frame(body, bg=LINE, width=1).pack(side="left", fill="y", padx=22, pady=12)
        run = tk.Frame(body, bg=BG)
        run.pack(side="left", fill="both", expand=True, anchor="n")

        f = self.section(prepare, "1", "책 이름")
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        self.name_entry = ttk.Entry(row, textvariable=self.name, font=(FONT, 10))
        self.name_entry.pack(side="left", fill="x", expand=True, ipady=3)
        self.folder_btn = self.button(row, "저장 폴더 바꾸기", self.choose_folder)
        self.folder_btn.pack(side="left", padx=(8, 0))
        tk.Label(f, textvariable=self.folder_text, bg=BG, fg=MUTED, font=(FONT, 9), anchor="w",
                 wraplength=int(370 * self.scale), justify="left").pack(fill="x", pady=(4, 0))

        f = self.section(prepare, "2", "캡처할 영역")
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        left = tk.Frame(row, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        self.region_btn = self.button(left, "영역 지정하기", self.pick_region, primary=True)
        self.region_btn.pack(anchor="w")
        tk.Label(left, textvariable=self.region_text, bg=BG, fg=MUTED, font=(FONT, 9), justify="left",
                 wraplength=int(250 * self.scale)).pack(anchor="w", pady=(6, 0))
        self.pw, self.ph = int(104 * self.scale), int(104 * self.scale)
        self.preview = tk.Canvas(row, width=self.pw, height=self.ph, bg=SOFT, highlightthickness=1,
                                 highlightbackground=LINE)
        self.preview.pack(side="right")
        self.preview.create_text(self.pw // 2, self.ph // 2, text="미리보기", fill=MUTED, font=(FONT, 9))

        f = self.section(prepare, "3", "페이지 넘기는 방법")
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        self.method_box = ttk.Combobox(row, textvariable=self.method, values=list(METHODS), state="readonly",
                                       font=(FONT, 10), width=24)
        self.method_box.pack(side="left", ipady=3)
        self.method_box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.spot_btn = self.button(row, "버튼 위치 지정", self.pick_spot)
        self.spot_label = tk.Label(f, textvariable=self.spot_text, bg=BG, fg=MUTED, font=(FONT, 9), anchor="w")
        self.spot_label.pack(fill="x", pady=(4, 0))

        f = self.section(run, "4", "캡처")
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        self.test_btn = self.button(row, f"{TEST_PAGES}장만 시험하기", lambda: self.start(TEST_PAGES))
        self.test_btn.pack(side="left", fill="x", expand=True)
        self.full_btn = self.button(row, "끝까지 캡처하기", lambda: self.start(0), primary=True)
        self.full_btn.pack(side="left", fill="x", expand=True, padx=(8, 0))
        tk.Label(f, text="멈추려면 ESC를 1초쯤 누르세요. 다음에 이어서 할 수 있어요.", bg=BG, fg=MUTED,
                 font=(FONT, 9), anchor="w").pack(fill="x", pady=(6, 0))

        f = self.section(run, "5", "결과")
        tk.Label(f, textvariable=self.saved, bg=BG, fg=INK, font=(FONT, 10), anchor="w").pack(fill="x", pady=(0, 6))
        grid = tk.Frame(f, bg=BG)
        grid.pack(fill="x")
        grid.columnconfigure((0, 1), weight=1, uniform="b")
        self.pdf_btn = self.button(grid, "저장된 이미지를 PDF로 변환", self.make_pdf)
        self.open_btn = self.button(grid, "PDF 열기", lambda: self.open(self.pdf))
        self.images_btn = self.button(grid, "저장된 이미지 보기", lambda: self.open(self.folder))
        self.clear_btn = self.button(grid, "이미지 지우고 처음부터", self.clear)
        for i, b in enumerate((self.pdf_btn, self.open_btn, self.images_btn, self.clear_btn)):
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 4) if i % 2 == 0 else (4, 0), pady=3)

        tk.Label(r, textvariable=self.status, bg=YELLOW, fg=INK, font=(FONT, 10, "bold"), anchor="w", justify="left",
                 padx=22, pady=10, wraplength=int(780 * self.scale)).pack(fill="x", pady=(6, 0))
        tk.Label(r, text="개인 학습용으로만 쓰고 파일은 공유하지 마세요. 이용하는 서비스의 약관도 확인하세요.",
                 bg=BG, fg=MUTED, font=(FONT, 9), padx=22, pady=9).pack(anchor="w")

    def section(self, parent, number, title):
        f = tk.Frame(parent, bg=BG, pady=9)
        f.pack(fill="x")
        head = tk.Frame(f, bg=BG)
        head.pack(fill="x", pady=(0, 6))
        tk.Label(head, text=number, bg=SOFT, fg=NAVY, font=(FONT, 10, "bold"), width=2).pack(side="left")
        tk.Label(head, text=title, bg=BG, fg=INK, font=(FONT, 11, "bold")).pack(side="left", padx=8)
        return f

    def button(self, parent, text, command, primary=False):
        bg, fg, over = (NAVY, "white", NAVY_DARK) if primary else (SOFT, INK, LINE)
        return tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=over,
                         activeforeground=fg, disabledforeground="#9AA0B2", font=(FONT, 10, "bold" if primary else "normal"),
                         relief="flat", bd=0, padx=14, pady=7, cursor="hand2")

    # ---------- 상태 ----------

    @property
    def folder(self):
        return self.base / self.name.get().strip()

    @property
    def pdf(self):
        return self.base / f"{self.name.get().strip()}.pdf"

    def name_ok(self):
        n = self.name.get().strip()
        return bool(n) and not any(c in '<>:"/\\|?*' for c in n) and not n.endswith(".")

    def say(self, text):
        self.status.set(text)

    def refresh(self):
        ok = self.name_ok()
        count = len(core.saved_pages(self.folder)) if ok else 0
        click = METHODS[self.method.get()] == "click"
        self.folder_text.set(f"저장 위치: {self.pdf}" if ok else '이름에는 < > : " / \\ | ? * 를 쓸 수 없어요.')
        self.saved.set(f"저장된 이미지 {count}장" if count else "아직 저장된 이미지가 없어요")
        if self.region:
            self.region_text.set(f"지정됨 ({self.region['width']} × {self.region['height']})\n"
                                 "뷰어 창을 옮기면 다시 지정하세요.")
        else:
            self.region_text.set("책 첫 페이지를 띄운 다음 누르고,\n페이지 부분만 드래그하세요.")
        if click:
            self.spot_btn.pack(side="left", padx=(8, 0))
            self.spot_text.set("위치 지정됨" if self.spot else "'다음' 버튼 위치를 지정하세요.")
        else:
            self.spot_btn.pack_forget()
            self.spot_text.set("안 넘어가면 다른 방법으로 바꿔 보세요.")

        def enable(b, on):
            b.config(state="normal" if on and not self.running else "disabled")

        ready = ok and self.region is not None and (not click or self.spot is not None)
        enable(self.test_btn, ready)
        enable(self.full_btn, ready)
        enable(self.pdf_btn, count > 0)
        enable(self.open_btn, ok and self.pdf.exists())
        enable(self.images_btn, count > 0)
        enable(self.clear_btn, count > 0)
        for b in (self.region_btn, self.spot_btn, self.folder_btn):
            enable(b, True)
        self.name_entry.config(state="disabled" if self.running else "normal")
        self.method_box.config(state="disabled" if self.running else "readonly")

    def load_settings(self):
        try:
            s = json.loads(SETTINGS.read_text(encoding="utf-8"))
            self.name.set(s["name"])
            self.base = Path(s["base"])
            if s["method"] in METHODS:
                self.method.set(s["method"])
            self.region = s["region"]
            self.spot = tuple(s["spot"]) if s["spot"] else None
        except (OSError, ValueError, KeyError, TypeError):
            pass  # 처음 실행이거나 설정 파일이 깨졌으면 기본값으로 시작한다

    def save_settings(self):
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            SETTINGS.write_text(json.dumps({
                "name": self.name.get(), "base": str(self.base), "method": self.method.get(),
                "region": self.region, "spot": self.spot}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass  # 설정을 못 남겨도 캡처는 할 수 있다

    # ---------- 버튼 동작 ----------

    def choose_folder(self):
        d = filedialog.askdirectory(initialdir=self.base if self.base.exists() else Path.home(), title="저장할 폴더")
        if d:
            self.base = Path(d)
            self.save_settings()
            self.refresh()

    def hidden(self, action):
        """이 창을 잠깐 숨기고 action을 실행한다."""
        self.root.withdraw()
        self.root.update()
        time.sleep(0.35)  # 창이 사라지는 애니메이션이 끝나기를 기다린다
        try:
            return action()
        finally:
            self.root.deiconify()
            self.root.lift()

    def pick_region(self):
        def action():
            region = core.select_region(self.root)
            if not region:
                return None
            self.root.update()
            time.sleep(0.2)
            with core.MSS() as sct:
                shot = sct.grab(region)
            return region, Image.frombytes("RGB", shot.size, shot.rgb)

        picked = self.hidden(action)
        if not picked:
            self.say("영역 지정을 취소했어요.")
            return
        self.region, img = picked
        if core.is_single_color(img):
            self.say("캡처한 화면이 한 가지 색이에요. 뷰어가 캡처를 막았거나 영역이 잘못됐을 수 있어요.")
        else:
            self.say(f"좋아요. 이제 '{TEST_PAGES}장만 시험하기'를 눌러 보세요.")
        img.thumbnail((self.pw - 8, self.ph - 8))
        self.preview_photo = ImageTk.PhotoImage(img, master=self.root)
        self.preview.delete("all")
        self.preview.create_image(self.pw // 2 + 1, self.ph // 2 + 1, image=self.preview_photo)
        self.save_settings()
        self.refresh()

    def pick_spot(self):
        spot = self.hidden(lambda: core.select_point(self.root))
        if spot:
            self.spot = spot
            self.save_settings()
        self.refresh()

    def open(self, path):
        try:
            open_path(path)
        except OSError as e:
            messagebox.showerror("열 수 없어요", f"{path}\n\n{e}")

    def clear(self):
        pages = core.saved_pages(self.folder)
        if messagebox.askyesno("처음부터", f"'{self.name.get().strip()}'에 저장된 이미지 {len(pages)}장을 지울까요?\n"
                               "되돌릴 수 없어요. PDF 파일은 그대로 둡니다."):
            self.delete_pages(pages)
            self.say("지웠어요. 책을 첫 페이지로 돌려놓고 시작하세요.")
            self.refresh()

    @staticmethod
    def delete_pages(pages):
        for p in pages:
            p.unlink(missing_ok=True)

    def start(self, limit):
        pages = core.saved_pages(self.folder)
        if pages:
            with Image.open(pages[-1]) as img:
                same = img.size == (self.region["width"], self.region["height"])
            answer = messagebox.askyesnocancel(
                "이어서 할까요?",
                f"이미 저장된 이미지가 {len(pages)}장 있어요.\n\n"
                "[예] 이어서 캡처: 책을 마지막으로 저장한 페이지에 두세요.\n"
                "[아니요] 지우고 처음부터: 책을 첫 페이지에 두세요."
                + ("" if same else "\n\n영역 크기가 저장된 이미지와 달라요. 처음부터 다시 하는 걸 권해요."))
            if answer is None:
                return
            if not answer:
                self.delete_pages(pages)
                pages = []
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            messagebox.showerror("폴더를 만들 수 없어요", str(e))
            return
        self.save_settings()
        self.running = True
        self.refresh()
        core.stop_requested.clear()
        self.show_mini()
        if core.WINDOWS:
            self.root.iconify()
        else:
            self.root.withdraw()
        args = (dict(self.region), self.folder, self.pdf, METHODS[self.method.get()], self.spot,
                len(pages) + limit if limit else 0)
        self.root.after(500, lambda: threading.Thread(target=self.work, args=args, daemon=True).start())

    def make_pdf(self):
        self.running = True
        self.refresh()
        self.say("PDF로 묶는 중이에요...")
        threading.Thread(target=self.pdf_work, args=(self.folder, self.pdf, "made"), daemon=True).start()

    # ---------- 백그라운드 작업 (tkinter를 직접 건드리지 않고 events로만 알린다) ----------

    def work(self, region, folder, pdf, method, spot, max_pages):
        result = "stopped"
        try:
            try:
                core.check_stop()  # 예전에 눌렀던 ESC 기록을 비운다
            except core.Stopped:
                pass
            x, y = region["left"] + region["width"] // 2, region["top"] + region["height"] // 2
            focused = method == "click" or activate_window_at(x, y)
            for left in range(3 if focused else 6, 0, -1):
                self.events.put(("mini", f"{left}초 뒤 시작" if focused else f"책 창을 한 번 클릭하세요 ({left})"))
                core.wait(1)

            def turn():
                if method == "click":
                    pyautogui.click(spot)
                else:
                    pyautogui.press(method)

            with core.MSS() as sct:
                def grab():
                    shot = sct.grab(region)
                    return Image.frombytes("RGB", shot.size, shot.rgb)

                result = core.capture(folder, grab, turn, max_pages, 5,
                                      on_save=lambda n: self.events.put(("mini", f"{n}장 저장")))
        except (core.Stopped, pyautogui.FailSafeException):
            pass
        except Exception as e:  # 창 프로그램이라 터미널이 없으니 화면에 보여 준다
            self.events.put(("done", "error", str(e) or type(e).__name__))
            return
        if result in ("limit", "end"):
            self.events.put(("mini", "PDF로 묶는 중"))
            self.pdf_work(folder, pdf, result)
        else:
            self.events.put(("done", result, ""))

    def pdf_work(self, folder, pdf, result):
        try:
            core.make_pdf(folder, pdf)
        except PermissionError:
            self.events.put(("done", "locked", ""))
        except Exception as e:
            self.events.put(("done", "error", str(e) or type(e).__name__))
        else:
            self.events.put(("done", result, ""))

    def poll(self):
        while True:
            try:
                kind, *data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "mini":
                self.mini_text.set(data[0])
            else:
                self.finish(*data)
        self.root.after(100, self.poll)

    def finish(self, result, detail):
        self.running = False
        if self.mini:
            self.mini.destroy()
            self.mini = None
        self.root.deiconify()
        self.root.lift()
        self.refresh()
        count = len(core.saved_pages(self.folder))
        self.say({
            "limit": "시험이 끝났어요. 'PDF 열기'로 화질과 순서를 확인하고, 괜찮으면 '끝까지 캡처하기'를 누르세요.",
            "end": f"다 됐어요! {count}장을 PDF로 만들었어요. 마지막 장을 확인해 보세요.",
            "made": f"{count}장을 PDF로 만들었어요.",
            "stopped": f"멈췄어요. {count}장까지 저장했어요. 이어서 하거나 PDF로 변환할 수 있어요.",
            "blank": "화면이 한 가지 색으로만 찍혀요. 뷰어가 캡처를 막았거나 영역이 잘못됐거나 빈 페이지예요.",
            "locked": "PDF가 다른 프로그램에서 열려 있어요. 닫고 '저장된 이미지를 PDF로 변환'을 누르세요.",
        }.get(result, f"문제가 생겼어요: {detail}"))

    # ---------- 진행 상황 작은 창 ----------

    def show_mini(self):
        """책 영역과 겹치지 않는 구석에 진행 상황을 띄운다. 자리가 없으면 띄우지 않는다."""
        self.mini_text = tk.StringVar(value="곧 시작해요")
        w, h = int(260 * self.scale), int(84 * self.scale)
        sw, sh, m = self.root.winfo_screenwidth(), self.root.winfo_screenheight(), int(16 * self.scale)
        bottom = sh - h - int(64 * self.scale)
        g = self.region

        def free(x, y):
            hit = (x < g["left"] + g["width"] and x + w > g["left"] and y < g["top"] + g["height"] and y + h > g["top"])
            on_spot = self.spot and x <= self.spot[0] <= x + w and y <= self.spot[1] <= y + h
            return not hit and not on_spot

        place = next((p for p in ((sw - w - m, m), (m, m), (sw - w - m, bottom), (m, bottom)) if free(*p)), None)
        if not place:
            return
        self.mini = win = tk.Toplevel(self.root, bg=NAVY)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{w}x{h}+{place[0]}+{place[1]}")
        tk.Label(win, textvariable=self.mini_text, bg=NAVY, fg="white", font=(FONT, 12, "bold")).pack(pady=(10, 4))
        tk.Button(win, text="멈추기 (ESC)", command=core.stop_requested.set, bg=YELLOW, fg=INK, relief="flat", bd=0,
                  activebackground="#F2D544", font=(FONT, 9), padx=12, pady=3, cursor="hand2").pack()
        win.update()

    def close(self):
        if self.running and not messagebox.askyesno("끝내기", "작업 중이에요. 멈추고 끝낼까요?"):
            return
        core.stop_requested.set()
        self.save_settings()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    if "--check" in sys.argv:  # exe가 제대로 만들어졌는지 확인할 때 쓴다: 창을 띄웠다가 바로 닫는다
        root.after(1500, root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
