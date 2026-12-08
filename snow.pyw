import os
import sys
import math
import random
import ctypes
import ctypes.wintypes as wt
import time
import threading
import queue
import subprocess

# До QApplication: координаты Qt и WinAPI в одних (физических) пикселях,
# иначе при масштабе Windows 125/150% снег "плывёт" относительно окон.
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")

try:
    import PyQt6
except ImportError:
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "PyQt6"])
    except Exception:
        ctypes.windll.user32.MessageBoxW(
            0, "Не удалось установить PyQt6.\nВыполни: pip install PyQt6", "Снегопад", 0x10)
        sys.exit(1)

try:
    import winsound
    HAS_SOUND = True
except ImportError:
    HAS_SOUND = False

from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QPolygonF, QCursor, QIcon, QPixmap, QAction,
    QPainterPath, QLinearGradient, QFont
)
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QLabel, QSlider, QPushButton,
    QHBoxLayout, QSystemTrayIcon, QMenu, QLayout,
)

# ================= WinAPI =================
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
byref = ctypes.byref

user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowW.restype = wt.HWND
user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowExW.restype = wt.HWND
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.ClientToScreen.restype = wt.BOOL
user32.SendMessageTimeoutW.argtypes = [
    wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT,
    ctypes.POINTER(ctypes.c_size_t)]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.UINT]
user32.SetWindowPos.restype = wt.BOOL
user32.GetForegroundWindow.restype = wt.HWND

kernel32.GetCurrentProcessId.restype = wt.DWORD
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL
kernel32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                    wt.DWORD, wt.DWORD]
kernel32.VirtualAllocEx.restype = ctypes.c_void_p
kernel32.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
kernel32.VirtualFreeEx.restype = wt.BOOL
kernel32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.ReadProcessMemory.restype = wt.BOOL
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.GetLastError.restype = wt.DWORD

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

if hasattr(user32, "GetWindowLongPtrW"):
    _GetLong = user32.GetWindowLongPtrW
    _SetLong = user32.SetWindowLongPtrW
    _GetLong.argtypes = [wt.HWND, ctypes.c_int]
    _GetLong.restype = ctypes.c_ssize_t
    _SetLong.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _SetLong.restype = ctypes.c_ssize_t
else:
    _GetLong = user32.GetWindowLongW
    _SetLong = user32.SetWindowLongW
    _GetLong.argtypes = [wt.HWND, ctypes.c_int]
    _GetLong.restype = ctypes.c_long
    _SetLong.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
    _SetLong.restype = ctypes.c_long


def _get_exstyle(hwnd):
    try:
        return int(_GetLong(hwnd, GWL_EXSTYLE))
    except Exception:
        return 0


# ================= Константы =================
CELL_W = 12
MAX_PILE_HEIGHT = 70
MAX_SNOW_DENSITY = 1200
GRAVITY = 900.0

GROUND_LIFT_PX = 0

TRACTOR_THRESHOLD = 1500
TRACTOR_COOLDOWN = 120.0
TRACTOR_SPEED = 400.0

SNOWMAN_KEEP_TIME = 45.0
SNOWMAN_MELT_TIME = 60.0
THROW_COOLDOWN = 0.35

ROLL_START_R = 8.0
ROLL_MIN_SPEED = 50.0
ROLL_IDLE_TIMEOUT = 0.35
ROLL_MIN_SNOW = 2.0
ROLL_CURSOR_REACH = 36.0
ROLL_LEAVE_HEIGHT = 110.0
ROLL_EAT_PER_PX = 0.6
ROLL_GROW_PER_SNOW = 0.09
ROLL_MAX_RADIUS = 55.0
ROLL_RESTART_DELAY = 0.25
ABSORB_RATIO = 1.15
SNAP_DIST = 46.0
MAX_STACKS = 24
SNOWMAN_PARTS = 3

TOY_GRAB_R = 24.0
TOY_BOX_W = 60
TOY_BOX_H = 30

SWEEP_RADIUS_GLOVE = 24
SWEEP_MIN_SPEED = 90.0

WINDOW_SAMPLE_INTERVAL = 2.0
ICON_SCAN_INTERVAL = 5.0
ENABLE_ICON_SNOW = True
SURFACE_DEPOSIT_RADIUS = 6

LVM_GETITEMCOUNT = 0x1004
LVM_GETITEMPOSITION = 0x1010
SMTO_ABORTIFHUNG = 0x0002


# ================= Поверхности =================
class Surface:
    __slots__ = ("x", "y", "w", "h", "kind", "hwnd",
                 "heights", "phase", "capacity")

    def __init__(self, x, y, w, h, kind, hwnd=None):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.kind = kind
        self.hwnd = hwnd
        count = max(5, min(512, int(w // CELL_W) + 1))
        self.heights = [0.0] * count
        self.capacity = [MAX_PILE_HEIGHT * 0.5] * count
        self.phase = random.uniform(0, 6.28)

    @property
    def step(self):
        return self.w / max(1, len(self.heights) - 1)

    def _index(self, local_x):
        if self.step <= 0:
            return 0
        return max(0, min(len(self.heights) - 1, int(local_x / self.step)))

    def height_at(self, local_x):
        if local_x < 0 or local_x > self.w or self.step <= 0:
            return 0.0
        f = local_x / self.step
        i = min(len(self.heights) - 2, max(0, int(f)))
        t = f - i
        return self.heights[i] * (1 - t) + self.heights[i + 1] * t

    def deposit(self, local_x, mass):
        if mass <= 0:
            return
        idx = self._index(local_x)
        for a in range(SURFACE_DEPOSIT_RADIUS + 1):
            for sign in ((-1, 1) if a > 0 else (0,)):
                j = idx + sign * a
                if 0 <= j < len(self.heights):
                    cap = self.capacity[j] - self.heights[j]
                    if cap > 0:
                        take = min(mass, cap)
                        self.heights[j] += take
                        mass -= take
                if mass <= 0:
                    return


def _get_window_rect(hwnd):
    r = wt.RECT()
    if user32.GetWindowRect(hwnd, byref(r)):
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    return None


def _get_class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def get_taskbar_rects():
    rects = []
    for cls in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
        hwnd = None
        while True:
            hwnd = user32.FindWindowExW(None, hwnd, cls, None)
            if not hwnd:
                break
            r = _get_window_rect(hwnd)
            if r and r[2] > 0 and r[3] > 0:
                rects.append(r)
    return rects


def _find_desktop_listview():
    progman = user32.FindWindowW("Progman", None)
    defview = user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None) if progman else None
    if not defview:
        ww = None
        while True:
            ww = user32.FindWindowExW(None, ww, "WorkerW", None)
            if not ww:
                break
            dv = user32.FindWindowExW(ww, None, "SHELLDLL_DefView", None)
            if dv:
                defview = dv
                break
    if not defview:
        return None
    return user32.FindWindowExW(defview, None, "SysListView32", None)


def scan_desktop_icons(screen_geo, limit=80):
    if not ENABLE_ICON_SNOW:
        return []
    lv = _find_desktop_listview()
    if not lv or not user32.IsWindowVisible(lv):
        return []
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(lv, byref(pid))
    hproc = kernel32.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid.value)
    if not hproc:
        return []
    surfaces = []
    remote = None
    try:
        remote = kernel32.VirtualAllocEx(hproc, None, 16, 0x1000, 0x04)
        if not remote:
            return []
        res = ctypes.c_size_t()
        ok = user32.SendMessageTimeoutW(lv, LVM_GETITEMCOUNT, 0, 0,
                                        SMTO_ABORTIFHUNG, 100, byref(res))
        if not ok:
            return []
        for i in range(min(int(res.value), limit)):
            ok = user32.SendMessageTimeoutW(lv, LVM_GETITEMPOSITION, i, remote,
                                            SMTO_ABORTIFHUNG, 100, byref(res))
            if not ok:
                break
            pt = wt.POINT()
            if not kernel32.ReadProcessMemory(hproc, remote, byref(pt),
                                              ctypes.sizeof(pt), None):
                break
            p = wt.POINT(pt.x, pt.y)
            if not user32.ClientToScreen(lv, byref(p)):
                continue
            x, y, w, h = p.x, p.y, 74, 84
            if (x < screen_geo.x() + screen_geo.width() and x + w > screen_geo.x()
                    and y < screen_geo.y() + screen_geo.height()
                    and y + h > screen_geo.y()):
                surfaces.append(Surface(x, y, w, h, "icon", -(i + 1)))
    except Exception:
        return []
    finally:
        if remote:
            kernel32.VirtualFreeEx(hproc, remote, 0, 0x8000)
        kernel32.CloseHandle(hproc)
    return surfaces


# ================= Звук =================
class SoundManager:
    def __init__(self):
        self.enabled = HAS_SOUND
        self._last_play = {}
        self._q = queue.Queue(maxsize=4)
        if HAS_SOUND:
            threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        while True:
            freq, dur = self._q.get()
            if not self.enabled:
                continue
            try:
                winsound.Beep(freq, dur)
            except Exception:
                self.enabled = False

    def play(self, name, freq, dur_ms, min_interval=0.15):
        if not self.enabled:
            return
        now = time.monotonic()
        if now - self._last_play.get(name, 0) < min_interval:
            return
        self._last_play[name] = now
        try:
            self._q.put_nowait((freq, dur_ms))
        except queue.Full:
            pass

    def crunch(self):        self.play("crunch", 180, 25, 0.08)
    def place(self):         self.play("place", 350, 40, 0.1)
    def throw(self):         self.play("throw", 600, 40, 0.1)
    def hit(self):           self.play("hit", 300, 90, 0.15)
    def snowman_made(self):  self.play("snowman", 800, 60, 0.3)
    def toy_pick(self):      self.play("toy_pick", 900, 35, 0.15)
    def toy_hang(self):      self.play("toy", 1200, 50, 0.2)
    def tractor(self):       self.play("tractor", 120, 200, 2.0)
    def star_hit(self):      self.play("star", 1500, 100, 0.1)

sound = SoundManager()


# ================= Модели =================
class Snowflake:
    def __init__(self, w, h):
        self.reset(w, h, True)

    def reset(self, w, h, spawn_anywhere=False):
        self.x = random.uniform(0, w)
        self.y = random.uniform(0, h) if spawn_anywhere else random.uniform(-100, -10)
        self.r = random.uniform(1.5, 4.0)
        self.vy = random.uniform(40, 120)
        self.phase = random.uniform(0, 6.28)
        self.amp = random.uniform(10, 40)


class Snowball:
    def __init__(self, x, y, r):
        self.x, self.y, self.r = x, y, r


class FlyingSnowball:
    def __init__(self, x, y, vx, vy):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.r = 7.0
        self.life = 3.0


class Toy:
    def __init__(self, x, y, color):
        self.x, self.y = x, y
        self.color = color
        self.attached = False
        self.attach_x = 0.0
        self.attach_y = 0.0


class BallStack:
    """Башенка: 1-2 снежка — башенка, 3 — снеговик."""
    def __init__(self, x, ground_y, radii):
        self.x = x
        self.ground_y = ground_y
        self.radii = list(radii)

    def centers(self):
        out = []
        y = self.ground_y
        for r in self.radii:
            y -= r
            out.append((y, r))
            y -= r
        return out

    def top_y(self):
        return self.ground_y - 2.0 * sum(self.radii)


class Snowman(BallStack):
    def __init__(self, x, ground_y, radii):
        super().__init__(x, ground_y, sorted(radii, reverse=True))
        self.age = 0.0
        self.melt = 1.0

    def tick(self, dt):
        self.age += dt
        if self.age > SNOWMAN_KEEP_TIME:
            self.melt -= dt / SNOWMAN_MELT_TIME
        return self.melt > 0


class SweptParticle:
    def __init__(self, x, y):
        self.x, self.y = x, y
        self.vx = random.uniform(-80, 80)
        self.vy = random.uniform(-40, 20)
        self.r = random.uniform(1.5, 3.0)
        self.life = 1.2

    def tick(self, dt):
        self.vy += 600 * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.life -= dt
        return self.life > 0


class StarTarget:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.r = 16.0
        self.reset(w, h)

    def reset(self, w, h):
        self.x = random.uniform(100, max(200, w - 100))
        self.y = random.uniform(100, max(200, h * 0.6))
        self.vx = random.uniform(-60, 60)
        self.vy = random.uniform(-40, 40)
        self.phase = random.uniform(0, 6.28)

    def tick(self, dt):
        self.phase += dt * 3.0
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.y += math.sin(self.phase) * 20 * dt
        if self.x < 50 or self.x > self.w - 50:
            self.vx *= -1
        if self.y < 50 or self.y > self.h * 0.7:
            self.vy *= -1


class FireworkParticle:
    def __init__(self, x, y, color):
        self.x, self.y = x, y
        self.vx = random.uniform(-150, 150)
        self.vy = random.uniform(-150, 50)
        self.r = random.uniform(1.5, 3.0)
        self.life = 1.0
        self.color = color

    def tick(self, dt):
        self.vy += 300 * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.life -= dt
        return self.life > 0


def _smooth_top_path(pts):
    """Гладкая кромка сугроба через середины отрезков (без дрожания)."""
    path = QPainterPath()
    path.moveTo(pts[0][0], pts[0][1])
    for i in range(1, len(pts) - 1):
        mx = (pts[i][0] + pts[i + 1][0]) * 0.5
        my = (pts[i][1] + pts[i + 1][1]) * 0.5
        path.quadTo(pts[i][0], pts[i][1], mx, my)
    path.lineTo(pts[-1][0], pts[-1][1])
    return path


# ================= Окно снега =================
class FlakeWindow(QWidget):
    def __init__(self, screen_geo, shared_state):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self.screen_geo = screen_geo
        self.setGeometry(screen_geo)
        self.w, self.h = self.width(), self.height()

        self.state = shared_state
        self.wind = 30.0
        self.time = 0.0
        self.snow_density = self.state["snow_density"]
        self.flakes = []

        self.num_cols = int(self.w // CELL_W) + 1
        self.ground_heights = [0.0] * self.num_cols

        self.stacks = []
        self.snowmen = []
        self.flying_snowballs = []
        self.swept = []
        self.fireworks = []

        self.cursor_pos = QCursor.pos()
        self.last_right_click = False
        self.mouse_history = []
        self.last_throw_time = 0.0
        self.last_cursor_local = (0, 0)
        self.last_roll_pos = None
        self.rolling_ball = None
        self.roll_idle_time = 0.0
        self.roll_restart = 0.0
        self.snap_target = None
        self._throw_start = None

        self.tractor_x = -200.0
        self.tractor_active = False
        self.tractor_cooldown = TRACTOR_COOLDOWN

        self.surfaces = []
        self.icon_surfaces = []
        self.surface_timer = 0.0
        self.icon_timer = 0.0
        self.relax_timer = 0.0
        self._our_pid = kernel32.GetCurrentProcessId()

        self.is_main = (screen_geo == QApplication.primaryScreen().geometry())
        
        self.star = StarTarget(self.w, self.h) if self.is_main else None

        if self.is_main:
            self.tree_pos = QPointF(self.w - 200, self.h)
            self.box_pos = QPointF(self.w - 350, self.h)
            self.toys = []
            self._garland = [(-55, -70), (-20, -82), (20, -76), (55, -68),
                             (-40, -120), (0, -132), (40, -116),
                             (-25, -160), (25, -156)]
            self._garland_colors = [QColor(255, 80, 80), QColor(255, 215, 0),
                                    QColor(80, 200, 255), QColor(255, 120, 220),
                                    QColor(120, 255, 120)]
            self._init_toys()
        else:
            self.tree_pos = QPointF(-1000, -1000)
            self.box_pos = QPointF(-1000, -1000)
            self.toys = []
            self._garland = []
            self._garland_colors = []
        self.carried_toy = None

        self.ground_y = float(self.h)
        self._update_ground()

        self._build_flakes()
        self._make_click_through()
        self._refresh_surfaces()

        self._last_tick = time.monotonic()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    def _make_click_through(self):
        try:
            hwnd = int(self.winId())
            ex = _get_exstyle(hwnd)
            _SetLong(hwnd, GWL_EXSTYLE,
                     ex | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE)
            user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0037)
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        self._make_click_through()

    def _init_toys(self):
        colors = [QColor(255, 60, 60), QColor(60, 220, 90), QColor(255, 215, 0),
                  QColor(60, 170, 255), QColor(255, 90, 220)]
        for _ in range(5):
            self.toys.append(Toy(self.box_pos.x() + random.randint(-20, 20),
                                 self.box_pos.y() - TOY_BOX_H + 10,
                                 random.choice(colors)))

    def _build_flakes(self):
        self.flakes = [Snowflake(self.w, self.ground_y) for _ in range(self.snow_density)]

    def set_density(self, v):
        v = max(0, min(MAX_SNOW_DENSITY, v))
        self.snow_density = v
        while len(self.flakes) < v:
            self.flakes.append(Snowflake(self.w, self.ground_y))
        while len(self.flakes) > v:
            self.flakes.pop()

    def _update_ground(self):
        sg = self.screen_geo
        bottom = sg.y() + sg.height()
        cx = sg.x() + sg.width() // 2
        ground = bottom
        for (x, y, w, h) in get_taskbar_rects():
            if (x <= cx < x + w and abs(y + h - bottom) <= 6
                    and y > sg.y() + sg.height() * 0.5):
                ground = min(ground, y)
        self.ground_y = max(sg.height() * 0.5, float(ground - sg.y() - GROUND_LIFT_PX))
        if self.is_main:
            self.tree_pos.setY(self.ground_y)
            self.box_pos.setY(self.ground_y)

    def _ground_index(self, lx):
        return max(0, min(self.num_cols - 1, int(lx // CELL_W)))

    def get_ground_height(self, lx):
        return self.ground_heights[self._ground_index(lx)]

    def ground_height_at(self, lx):
        if lx < 0 or lx > self.w:
            return 0.0
        f = lx / CELL_W
        i = max(0, min(self.num_cols - 2, int(f)))
        t = f - i
        return self.ground_heights[i] * (1 - t) + self.ground_heights[i + 1] * t

    def _ground_top(self, lx):
        return self.ground_y - self.ground_height_at(lx)

    def deposit_ground(self, lx, mass):
        if mass <= 0:
            return
        idx = self._ground_index(lx)
        for a in range(SURFACE_DEPOSIT_RADIUS + 1):
            for sign in ((-1, 1) if a > 0 else (0,)):
                j = idx + sign * a
                if 0 <= j < self.num_cols:
                    cap = MAX_PILE_HEIGHT - self.ground_heights[j]
                    if cap > 0:
                        take = min(mass, cap)
                        self.ground_heights[j] += take
                        mass -= take
                if mass <= 0:
                    return

    def remove_ground_snow(self, lx, amount):
        idx = self._ground_index(lx)
        self.ground_heights[idx] = max(0.0, self.ground_heights[idx] - amount)

    def _relax_ground(self):
        hs = self.ground_heights
        for i in range(self.num_cols - 1):
            d = hs[i] - hs[i + 1]
            if abs(d) > 10.0:
                t = d * 0.06
                hs[i] = max(0.0, hs[i] - t)
                hs[i + 1] = min(MAX_PILE_HEIGHT, hs[i + 1] + t)

    def _near_ground(self, lx, ly):
        return (self._ground_top(lx) - ROLL_CURSOR_REACH) <= ly <= (self.ground_y + 8.0)

    def _over_tree(self, lx, ly):
        if not self.is_main:
            return False
        tx, ty = self.tree_pos.x(), self.tree_pos.y()
        if not (ty - 215 <= ly <= ty - 5):
            return False
        t = max(0.0, min(1.0, (ly - (ty - 205)) / 190.0))
        return abs(lx - tx) <= 15 + 80 * t + 14

    def _desktop_visible(self):
        fg = user32.GetForegroundWindow()
        if not fg:
            return True
        cls = _get_class_name(fg)
        return cls in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")

    def tick(self):
        now = time.monotonic()
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now
        if self.state["paused"]:
            return
        self.time += dt
        self.cursor_pos = QCursor.pos()
        self.wind = 30.0 + 40.0 * math.sin(self.time / 8.0)

        lx = self.cursor_pos.x() - self.screen_geo.x()
        ly = self.cursor_pos.y() - self.screen_geo.y()
        cursor_here = self.screen_geo.contains(self.cursor_pos)
        
        left_clicked = (user32.GetAsyncKeyState(0x01) & 0x8000) != 0

        if cursor_here:
            self.mouse_history.append((self.cursor_pos.x(), self.cursor_pos.y(), now))
            if len(self.mouse_history) > 8:
                self.mouse_history.pop(0)

            if self.carried_toy is not None:
                self.carried_toy.x = lx
                self.carried_toy.y = ly
                self.last_roll_pos = (lx, ly)
                self.last_cursor_local = (lx, ly)
            else:
                self._update_rolling(lx, ly, dt)
                if self.rolling_ball is None:
                    self._sweep_with_cursor(lx, ly, dt)
                else:
                    self.last_cursor_local = (lx, ly)

            if left_clicked and not self.last_right_click:
                self._on_click_press()
            elif not left_clicked and self.last_right_click:
                self._on_click_release()
        else:
            self.mouse_history.clear()
            self.last_roll_pos = None
            self.last_cursor_local = (lx, ly)
            if self.rolling_ball is not None:
                self._drop_rolling_ball()
        self.last_right_click = left_clicked

        self._settle_ground_objects()
        
        if self.is_main:
            for toy in self.toys:
                if not toy.attached and toy is not self.carried_toy:
                    if toy.y > self.box_pos.y() - TOY_BOX_H + 10:
                        toy.y = self.box_pos.y() - TOY_BOX_H + 10

        self._update_flying_snowballs(dt)
        self._update_tractor(dt)
        self._update_snowflakes(dt)

        if self.star:
            self.star.tick(dt)

        for sm in list(self.snowmen):
            if not sm.tick(dt):
                self.snowmen.remove(sm)
                self.state["score_snowmen"] = max(0, self.state["score_snowmen"] - 1)

        self.surface_timer -= dt
        if self.surface_timer <= 0:
            self.surface_timer = WINDOW_SAMPLE_INTERVAL
            self._refresh_surfaces()

        self.relax_timer -= dt
        if self.relax_timer <= 0:
            self.relax_timer = 0.15
            self._relax_ground()

        self.swept = [s for s in self.swept if s.tick(dt)]
        self.fireworks = [f for f in self.fireworks if f.tick(dt)]
        self.update()

    def _refresh_surfaces(self):
        try:
            self.icon_timer -= WINDOW_SAMPLE_INTERVAL
            if self.icon_timer <= 0:
                self.icon_timer = ICON_SCAN_INTERVAL
                self.icon_surfaces = scan_desktop_icons(self.screen_geo)
            
            self.surfaces = list(self.icon_surfaces)
        except Exception:
            return
        self._update_ground()

    def _settle_ground_objects(self):
        for st in self.stacks:
            st.ground_y = self._ground_top(st.x)
        for sm in self.snowmen:
            sm.ground_y = self._ground_top(sm.x)

    def _update_rolling(self, lx, ly, dt):
        if self.roll_restart > 0.0:
            self.roll_restart -= dt
        if self.last_roll_pos is None:
            speed = 0.0
        else:
            speed = math.hypot(lx - self.last_roll_pos[0],
                               ly - self.last_roll_pos[1]) / max(dt, 1e-4)
        self.last_roll_pos = (lx, ly)

        near = self._near_ground(lx, ly)

        if self.rolling_ball is None:
            self.snap_target = None
            if (near and self.get_ground_height(lx) >= ROLL_MIN_SNOW
                    and speed > ROLL_MIN_SPEED and self.roll_restart <= 0.0):
                self.rolling_ball = Snowball(lx, self._ground_top(lx) - ROLL_START_R,
                                             ROLL_START_R)
                self.roll_idle_time = 0.0
            return

        ball = self.rolling_ball
        if ly < self._ground_top(lx) - ROLL_LEAVE_HEIGHT:
            self._drop_rolling_ball()
            return

        prev_bx = ball.x
        ball.x += (lx - ball.x) * min(1.0, 14.0 * dt)
        ball.x = max(4.0, min(self.w - 4.0, ball.x))
        ball.y = self._ground_top(ball.x) - ball.r

        rolled = abs(ball.x - prev_bx)
        available = self.get_ground_height(ball.x)
        if near and rolled > 0.15 and available > 0.3:
            eat = min(rolled * ROLL_EAT_PER_PX, available)
            self.remove_ground_snow(ball.x, eat)
            ball.r = min(ROLL_MAX_RADIUS, ball.r + eat * ROLL_GROW_PER_SNOW)
            if random.random() < 6.0 * dt:
                sound.crunch()

        for st in list(self.stacks):
            if len(st.radii) == 1 and ball.r >= st.radii[0] * ABSORB_RATIO:
                if abs(st.x - ball.x) < ball.r + st.radii[0] * 0.5:
                    ball.r = min(ROLL_MAX_RADIUS, math.hypot(ball.r, st.radii[0]))
                    self.stacks.remove(st)
                    for _ in range(4):
                        self.swept.append(SweptParticle(st.x, self._ground_top(st.x) - 6))
                    sound.crunch()

        self.snap_target = None
        best, best_d = None, 1e9
        for st in self.stacks:
            if len(st.radii) >= SNOWMAN_PARTS:
                continue
            d = abs(st.x - ball.x)
            if d < SNAP_DIST + ball.r and d < best_d:
                best, best_d = st, d
        if best is not None:
            self.snap_target = best
            ball.x += (best.x - ball.x) * min(1.0, 5.0 * dt)
            ball.y = self._ground_top(ball.x) - ball.r

        if near and speed >= ROLL_MIN_SPEED * 0.4:
            self.roll_idle_time = 0.0
        else:
            self.roll_idle_time += dt
        if self.roll_idle_time >= ROLL_IDLE_TIMEOUT or ball.r >= ROLL_MAX_RADIUS:
            self._drop_rolling_ball()

    def _drop_rolling_ball(self):
        ball = self.rolling_ball
        if ball is None:
            return
        target = self.snap_target if self.snap_target in self.stacks else None
        if target is None:
            for st in self.stacks:
                if len(st.radii) < SNOWMAN_PARTS:
                    if abs(st.x - ball.x) < (st.radii[-1] + ball.r) * 0.8:
                        target = st
                        break
        if target is not None:
            target.radii.append(ball.r)
            if len(target.radii) >= SNOWMAN_PARTS:
                sm = Snowman(target.x, self._ground_top(target.x), target.radii)
                self.stacks.remove(target)
                self.snowmen.append(sm)
                self.state["score_snowmen"] += 1
                for _ in range(8):
                    self.swept.append(SweptParticle(sm.x, sm.top_y() + 10))
                sound.snowman_made()
            else:
                sound.place()
        else:
            self.stacks.append(BallStack(ball.x, self._ground_top(ball.x), [ball.r]))
            if len(self.stacks) > MAX_STACKS:
                self.stacks.pop(0)
            sound.place()
        self.rolling_ball = None
        self.snap_target = None
        self.roll_idle_time = 0.0
        self.roll_restart = ROLL_RESTART_DELAY

    def _sweep_with_cursor(self, lx, ly, dt):
        prev_x, prev_y = self.last_cursor_local
        dist = math.hypot(lx - prev_x, ly - prev_y)
        self.last_cursor_local = (lx, ly)
        if dist / max(dt, 1e-4) < SWEEP_MIN_SPEED:
            return

        radius = SWEEP_RADIUS_GLOVE
        strength = min(2.0, dist * 0.15)

        screen_x = lx + self.screen_geo.x()
        screen_y = ly + self.screen_geo.y()

        desktop_vis = self._desktop_visible()
        if desktop_vis:
            for surf in self.surfaces:
                if (surf.x - radius <= screen_x <= surf.x + surf.w + radius
                        and abs(screen_y - surf.y) <= radius * 2):
                    local_x = screen_x - surf.x
                    for i, h in enumerate(surf.heights):
                        cx = i * surf.step
                        if abs(cx - local_x) <= radius and h > 0:
                            surf.heights[i] = max(0.0, h - strength)
                            if random.random() < 0.3:
                                self.swept.append(SweptParticle(
                                    surf.x + cx - self.screen_geo.x(),
                                    surf.y - self.screen_geo.y()))

        gt = self._ground_top(lx)
        if gt - 30.0 <= ly <= self.ground_y + 8.0:
            cells = int(radius // CELL_W) + 1
            idx = self._ground_index(lx)
            for off in range(-cells, cells + 1):
                j = idx + off
                if 0 <= j < self.num_cols and self.ground_heights[j] > 0:
                    self.ground_heights[j] = max(0.0, self.ground_heights[j] - strength * 0.6)
                    if random.random() < 0.3:
                        self.swept.append(SweptParticle(j * CELL_W, gt))

    def _on_click_press(self):
        lx = self.cursor_pos.x() - self.screen_geo.x()
        ly = self.cursor_pos.y() - self.screen_geo.y()

        if self.carried_toy is not None:
            toy = self.carried_toy
            if self._over_tree(lx, ly):
                toy.attached = True
                toy.attach_x = toy.x - self.tree_pos.x()
                toy.attach_y = toy.y - self.tree_pos.y()
                self.state["score_toys"] += 1
                sound.toy_hang()
            else:
                toy.x = lx
                toy.y = min(ly, self.box_pos.y() - TOY_BOX_H + 10)
                sound.place()
            self.carried_toy = None
            self._throw_start = None
            return

        for toy in self.toys:
            px = self.tree_pos.x() + toy.attach_x if toy.attached else toy.x
            py = self.tree_pos.y() + toy.attach_y if toy.attached else toy.y
            if math.hypot(px - lx, py - ly) < TOY_GRAB_R:
                if toy.attached:
                    toy.attached = False
                    self.state["score_toys"] = max(0, self.state["score_toys"] - 1)
                toy.x, toy.y = lx, ly
                self.carried_toy = toy
                sound.toy_pick()
                self._throw_start = None
                return
                
        self._throw_start = (lx, ly, time.monotonic())

    def _on_click_release(self):
        if self._throw_start is None:
            return
            
        start_lx, start_ly, start_time = self._throw_start
        self._throw_start = None
        
        lx = self.cursor_pos.x() - self.screen_geo.x()
        ly = self.cursor_pos.y() - self.screen_geo.y()
        
        if (time.monotonic() - start_time) < 0.5 and (math.hypot(lx - start_lx, ly - start_ly) > 20 or self._near_ground(lx, ly)):
            if (time.monotonic() - self.last_throw_time) > THROW_COOLDOWN:
                self._throw_snowball(start_lx, start_ly, lx, ly)
                self.last_throw_time = time.monotonic()

    def _throw_snowball(self, start_lx, start_ly, end_lx, end_ly):
        vx = (end_lx - start_lx) * 6.0
        vy = (end_ly - start_ly) * 6.0
        
        if abs(vx) < 10 and abs(vy) < 10:
            vx = random.uniform(-100, 100)
            vy = -700
            
        speed = math.hypot(vx, vy)
        if speed > 1400.0:
            vx *= 1400.0 / speed
            vy *= 1400.0 / speed
            
        vy = min(vy, -400.0)
        vx = max(-1000.0, min(1000.0, vx))
        
        self.flying_snowballs.append(FlyingSnowball(start_lx, start_ly, vx, vy))
        self.state["thrown_snowballs"] = self.state.get("thrown_snowballs", 0) + 1
        sound.throw()

    def _update_flying_snowballs(self, dt):
        for fb in list(self.flying_snowballs):
            fb.vy += GRAVITY * dt
            fb.x += fb.vx * dt
            fb.y += fb.vy * dt
            fb.life -= dt

            hit = False

            if self.star:
                if math.hypot(fb.x - self.star.x, fb.y - self.star.y) < self.star.r + fb.r:
                    self.state["score_stars"] += 1
                    sound.star_hit()
                    for _ in range(20):
                        self.fireworks.append(FireworkParticle(
                            self.star.x, self.star.y, 
                            random.choice([QColor(255, 220, 50), QColor(255, 100, 50), QColor(255, 255, 255)])))
                    self.star.reset(self.w, self.h)
                    hit = True

            if not hit:
                for sm in list(self.snowmen):
                    if any(math.hypot(fb.x - sm.x, fb.y - cy) < r + fb.r
                           for (cy, r) in sm.centers()):
                        for (cy, r) in sm.centers():
                            for _ in range(4):
                                self.swept.append(SweptParticle(sm.x, cy))
                        self.snowmen.remove(sm)
                        self.state["score_snowmen"] = max(0, self.state["score_snowmen"] - 1)
                        sound.hit()
                        hit = True
                        break
            if hit:
                self.flying_snowballs.remove(fb)
                continue

            for st in list(self.stacks):
                cy, r = st.centers()[-1]
                if math.hypot(fb.x - st.x, fb.y - cy) < r + fb.r:
                    st.radii.pop()
                    for _ in range(4):
                        self.swept.append(SweptParticle(st.x, cy))
                    if not st.radii:
                        self.stacks.remove(st)
                    sound.hit()
                    hit = True
                    break
            if hit:
                self.flying_snowballs.remove(fb)
                continue

            if fb.y + fb.r >= self._ground_top(fb.x):
                self.deposit_ground(fb.x, 6.0)
                self.flying_snowballs.remove(fb)
                continue
            if fb.life <= 0 or fb.x < -50 or fb.x > self.w + 50:
                self.flying_snowballs.remove(fb)

    def _update_tractor(self, dt):
        if self.tractor_cooldown > 0:
            self.tractor_cooldown -= dt
        if (sum(self.ground_heights) > TRACTOR_THRESHOLD
                and not self.tractor_active and self.tractor_cooldown <= 0):
            self.tractor_active = True
            self.tractor_x = -200.0
            sound.tractor()
        if self.tractor_active:
            self.tractor_x += TRACTOR_SPEED * dt
            i0 = int((self.tractor_x + 40) // CELL_W)
            i1 = int((self.tractor_x + 80) // CELL_W)
            for i in range(i0, i1 + 1):
                if 0 <= i < self.num_cols:
                    if self.ground_heights[i] > 1.0 and random.random() < 0.35:
                        self.swept.append(SweptParticle(i * CELL_W, self.ground_y - 4))
                    self.ground_heights[i] = 0.0
            if self.tractor_x > self.w + 200:
                self.tractor_active = False
                self.tractor_cooldown = TRACTOR_COOLDOWN

    def _update_snowflakes(self, dt):
        sgx, sgy = self.screen_geo.x(), self.screen_geo.y()
        
        clx = self.cursor_pos.x() - sgx
        cly = self.cursor_pos.y() - sgy
        cursor_here = self.screen_geo.contains(self.cursor_pos)

        for f in self.flakes:
            f.phase += dt * 2.0
            prev_sy = f.y + sgy
            f.x += (self.wind + f.amp * math.sin(f.phase)) * dt
            f.y += f.vy * dt

            if cursor_here:
                dist_to_cursor = math.hypot(f.x - clx, f.y - cly)
                if dist_to_cursor < 60.0:
                    force = (60.0 - dist_to_cursor) / 60.0
                    angle = math.atan2(f.y - cly, f.x - clx)
                    f.x += math.cos(angle) * force * 150 * dt
                    f.y += math.sin(angle) * force * 150 * dt

            if f.x < -10:
                f.x = self.w + 10
            elif f.x > self.w + 10:
                f.x = -10

            if f.y >= self._ground_top(f.x) - f.r * 0.5:
                self.deposit_ground(f.x, f.r * 0.5)
                f.reset(self.w, self.ground_y)
                continue

            if self.surfaces:
                desktop_vis = self._desktop_visible()
                if desktop_vis:
                    sx, sy = f.x + sgx, f.y + sgy
                    tol = max(6.0, f.vy * dt + 2.0)
                    for surf in self.surfaces:
                        if (surf.x <= sx <= surf.x + surf.w
                                and prev_sy <= surf.y + tol and sy >= surf.y - tol):
                            surf.deposit(sx - surf.x, 0.35 * f.r)
                            f.reset(self.w, self.ground_y)
                            break

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)

        if self.surfaces:
            desktop_vis = self._desktop_visible()
            if desktop_vis:
                for surf in self.surfaces:
                    local_x = surf.x - self.screen_geo.x()
                    local_y = surf.y - self.screen_geo.y()
                    if local_x > self.w or local_x + surf.w < 0:
                        continue
                    self._draw_surface_snow(p, surf, local_x, local_y)

        self._draw_ground_snow(p)
        self._draw_tree(p)

        if self.is_main:
            if self.star:
                self._draw_star(p, self.star)
            p.setBrush(QColor(139, 69, 19))
            p.drawRoundedRect(int(self.box_pos.x() - TOY_BOX_W/2), int(self.box_pos.y() - TOY_BOX_H),
                              TOY_BOX_W, TOY_BOX_H, 5, 5)

        clx = self.cursor_pos.x() - self.screen_geo.x()
        cly = self.cursor_pos.y() - self.screen_geo.y()

        for toy in self.toys:
            if toy is self.carried_toy:
                continue
            px = self.tree_pos.x() + toy.attach_x if toy.attached else toy.x
            py = self.tree_pos.y() + toy.attach_y if toy.attached else toy.y
            
            if self.carried_toy is None and math.hypot(px - clx, py - cly) < TOY_GRAB_R:
                p.setPen(QPen(QColor(255, 255, 255, 180), 2))
            else:
                p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(toy.color)
            p.drawEllipse(QPointF(px, py), 8, 8)
        p.setPen(Qt.PenStyle.NoPen)

        for st in self.stacks:
            for (cy, r) in st.centers():
                p.setBrush(QColor(250, 252, 255))
                p.drawEllipse(QPointF(st.x, cy), r, r)

        if self.snap_target is not None and self.snap_target in self.stacks:
            st = self.snap_target
            cy, r = st.centers()[-1]
            p.setPen(QPen(QColor(120, 220, 255, 200), 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(st.x, cy), r + 4, r + 4)
            if self.rolling_ball is not None:
                br = self.rolling_ball.r
                p.setBrush(QColor(160, 220, 255, 70))
                p.drawEllipse(QPointF(st.x, st.top_y() - br), br, br)
            p.setPen(Qt.PenStyle.NoPen)

        for sm in self.snowmen:
            self._draw_snowman(p, sm)

        if self.rolling_ball:
            p.setPen(QPen(QColor(160, 220, 255), 2))
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(QPointF(self.rolling_ball.x, self.rolling_ball.y),
                          self.rolling_ball.r, self.rolling_ball.r)
            p.setPen(Qt.PenStyle.NoPen)

        p.setBrush(QColor(255, 255, 255))
        for fb in self.flying_snowballs:
            p.drawEllipse(QPointF(fb.x, fb.y), fb.r, fb.r)

        if self.tractor_active:
            self._draw_tractor(p)

        for s in self.swept:
            alpha = int(255 * max(0.0, s.life / 1.2))
            p.setBrush(QColor(255, 255, 255, alpha))
            p.drawEllipse(QPointF(s.x, s.y), s.r, s.r)

        for f in self.fireworks:
            alpha = int(255 * max(0.0, f.life / 1.0))
            c = QColor(f.color)
            c.setAlpha(alpha)
            p.setBrush(c)
            p.drawEllipse(QPointF(f.x, f.y), f.r, f.r)

        if self.carried_toy is not None:
            toy = self.carried_toy
            p.setPen(QPen(QColor(255, 255, 255, 220), 2))
            p.setBrush(toy.color)
            p.drawEllipse(QPointF(toy.x, toy.y), 9, 9)
            p.setPen(Qt.PenStyle.NoPen)

        p.setBrush(QColor(255, 255, 255, 230))
        for f in self.flakes:
            p.drawEllipse(QPointF(f.x, f.y), f.r, f.r)

        p.end()

    def _draw_star(self, p, star):
        points = []
        for i in range(10):
            r = star.r if i % 2 == 0 else star.r * 0.4
            angle = i * math.pi / 5 + star.phase
            points.append(QPointF(star.x + r * math.cos(angle), star.y + r * math.sin(angle)))
        
        p.setBrush(QColor(255, 215, 0, 100))
        p.drawEllipse(QPointF(star.x, star.y), star.r * 1.5, star.r * 1.5)
        
        p.setBrush(QColor(255, 215, 0))
        p.setPen(QPen(QColor(255, 255, 200), 2))
        p.drawPolygon(QPolygonF(points))
        p.setPen(Qt.PenStyle.NoPen)

    def _draw_surface_snow(self, p, surf, local_x, local_y):
        hs = surf.heights
        idxs = [i for i, h in enumerate(hs) if h > 0.3]
        if not idxs:
            return
        a = max(0, idxs[0] - 1)
        b = min(len(hs) - 1, idxs[-1] + 1)
        step = surf.step
        pts = []
        for i in range(a, b + 1):
            h = hs[i]
            if h > 1.5:
                h *= 1.0 + 0.05 * math.sin(i * 1.7 + surf.phase)
            pts.append((local_x + i * step, local_y - max(0.0, h)))
        if len(pts) < 2:
            return
        top = _smooth_top_path(pts)
        fill = QPainterPath(top)
        fill.lineTo(pts[-1][0], local_y + 4)
        fill.lineTo(pts[0][0], local_y + 4)
        fill.closeSubpath()
        grad = QLinearGradient(0, local_y - MAX_PILE_HEIGHT, 0, local_y + 4)
        grad.setColorAt(0, QColor(255, 255, 255, 250))
        grad.setColorAt(1, QColor(220, 235, 255, 240))
        p.setBrush(grad)
        p.drawPath(fill)
        p.setPen(QPen(QColor(255, 255, 255, 240), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(top)
        p.setPen(Qt.PenStyle.NoPen)

    def _draw_ground_snow(self, p):
        hs = self.ground_heights
        idxs = [i for i, h in enumerate(hs) if h > 0.3]
        if not idxs:
            return
        a = max(0, idxs[0] - 1)
        b = min(self.num_cols - 1, idxs[-1] + 1)
        pts = []
        for i in range(a, b + 1):
            h = hs[i]
            if h > 1.5:
                h *= 1.0 + 0.05 * math.sin(i * 1.7)
            pts.append((i * CELL_W, self.ground_y - max(0.0, h)))
        if len(pts) < 2:
            return
        top = _smooth_top_path(pts)
        fill = QPainterPath(top)
        fill.lineTo(pts[-1][0], self.ground_y)
        fill.lineTo(pts[0][0], self.ground_y)
        fill.closeSubpath()
        grad = QLinearGradient(0, self.ground_y - MAX_PILE_HEIGHT, 0, self.ground_y)
        grad.setColorAt(0, QColor(255, 255, 255, 250))
        grad.setColorAt(1, QColor(215, 230, 250, 245))
        p.setBrush(grad)
        p.drawPath(fill)
        p.setPen(QPen(QColor(255, 255, 255, 240), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(top)
        p.setPen(Qt.PenStyle.NoPen)

    def _draw_tree(self, p):
        if not self.is_main:
            return
        tx, ty = self.tree_pos.x(), self.tree_pos.y()
        p.setBrush(QColor(100, 50, 0))
        p.drawRect(int(tx - 10), int(ty - 30), 20, 30)
        p.setBrush(QColor(20, 100, 50))
        p.drawPolygon(QPolygonF([
            QPointF(tx, ty - 200), QPointF(tx - 90, ty - 60), QPointF(tx + 90, ty - 60),
        ]))
        p.drawPolygon(QPolygonF([
            QPointF(tx, ty - 150), QPointF(tx - 70, ty - 20), QPointF(tx + 70, ty - 20),
        ]))
        p.setBrush(QColor(255, 255, 255, 200))
        p.drawPolygon(QPolygonF([
            QPointF(tx, ty - 200), QPointF(tx - 20, ty - 160), QPointF(tx + 20, ty - 160),
        ]))
        for i, (gx, gy) in enumerate(self._garland):
            c = QColor(self._garland_colors[i % len(self._garland_colors)])
            c.setAlphaF(0.55 + 0.45 * math.sin(self.time * 3.0 + i * 1.3))
            p.setBrush(c)
            p.drawEllipse(QPointF(tx + gx, ty + gy), 3.5, 3.5)
        glow = 0.6 + 0.4 * math.sin(self.time * 2.0)
        p.setBrush(QColor(255, 220, 90, int(90 * glow)))
        p.drawEllipse(QPointF(tx, ty - 204), 9, 9)
        p.setBrush(QColor(255, 220, 90))
        p.drawEllipse(QPointF(tx, ty - 204), 5, 5)

        if self.carried_toy is not None:
            pulse = 0.5 + 0.5 * math.sin(self.time * 4.0)
            p.setPen(QPen(QColor(120, 220, 255, int(120 + 100 * pulse)), 2,
                          Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolygon(QPolygonF([
                QPointF(tx, ty - 212), QPointF(tx - 108, ty - 8), QPointF(tx + 108, ty - 8),
            ]))
            p.setPen(QColor(210, 240, 255, 230))
            p.drawText(QPointF(tx - 82, ty - 224), "ЛКМ — повесить игрушку")
            p.setPen(Qt.PenStyle.NoPen)

    def _draw_snowman(self, p, sm):
        a = int(255 * max(0.15, sm.melt))
        cs = sm.centers()
        p.setBrush(QColor(240, 245, 255, a))
        for (cy, r) in cs:
            p.drawEllipse(QPointF(sm.x, cy), r, r)
        if len(cs) < 3:
            return
        (by, br), (my, mr), (hy, hr) = cs[0], cs[1], cs[2]
        p.setPen(QPen(QColor(110, 70, 30, a), 3))
        p.drawLine(QPointF(sm.x - mr * 0.8, my - mr * 0.2),
                   QPointF(sm.x - mr - 16, my - mr * 0.9))
        p.drawLine(QPointF(sm.x + mr * 0.8, my - mr * 0.2),
                   QPointF(sm.x + mr + 16, my - mr * 0.9))
        p.setPen(Qt.PenStyle.NoPen)
        p.setPen(QPen(QColor(220, 60, 60, a), 4))
        p.drawLine(QPointF(sm.x - hr * 0.85, hy + hr * 0.8),
                   QPointF(sm.x + hr * 0.85, hy + hr * 0.8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, a))
        p.drawEllipse(QPointF(sm.x - hr * 0.3, hy - hr * 0.15), 2, 2)
        p.drawEllipse(QPointF(sm.x + hr * 0.3, hy - hr * 0.15), 2, 2)
        p.drawEllipse(QPointF(sm.x, my - mr * 0.3), 2, 2)
        p.drawEllipse(QPointF(sm.x, my + mr * 0.2), 2, 2)
        p.setBrush(QColor(255, 120, 0, a))
        p.drawPolygon(QPolygonF([
            QPointF(sm.x, hy + hr * 0.05),
            QPointF(sm.x + hr * 0.95, hy + hr * 0.2),
            QPointF(sm.x, hy + hr * 0.35),
        ]))

    def _draw_tractor(self, p):
        tx = self.tractor_x
        ty = self.ground_y
        p.setBrush(QColor(255, 200, 0))
        p.drawRect(int(tx - 60), int(ty - 60), 80, 40)
        p.setBrush(QColor(255, 255, 255))
        p.drawRect(int(tx + 20), int(ty - 55), 30, 35)
        p.setBrush(QColor(150, 200, 255))
        p.drawRect(int(tx + 25), int(ty - 50), 20, 15)
        p.setBrush(QColor(150, 150, 150))
        p.drawPolygon(QPolygonF([
            QPointF(tx + 50, ty - 35), QPointF(tx + 78, ty - 5),
            QPointF(tx + 78, ty), QPointF(tx + 50, ty - 10),
        ]))
        p.setBrush(QColor(30, 30, 30))
        p.drawEllipse(QPointF(tx - 30, ty - 20), 20, 20)
        p.drawEllipse(QPointF(tx + 30, ty - 15), 15, 15)
        if int(self.time * 4) % 2 == 0:
            p.setBrush(QColor(255, 50, 50))
            p.drawEllipse(QPointF(tx - 45, ty - 65), 6, 6)


# ================= Панель управления =================
class ControlPanel(QWidget):
    def __init__(self, windows, state):
        super().__init__()
        self.windows = windows
        self.state = state
        self.setWindowTitle("Управление ❄️")
        self.setFixedWidth(340)
        self.setStyleSheet("""
            QWidget { background-color: #2b2b2b; color: white; }
            QLabel { background-color: transparent; }
            QPushButton {
                background-color: #3a3a3a; border: 1px solid #555;
                border-radius: 4px; padding: 4px;
            }
            QPushButton:hover { background-color: #4a4a4a; }
            QPushButton:checked { background-color: #4a6fc0; border-color: #6a8fd0; }
            QLabel#help {
                background-color: #232323; border: 1px solid #444;
                border-radius: 6px; padding: 8px; font-size: 11px;
            }
            QLabel#score { font-size: 12px; padding: 2px 0; }
        """)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)

        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

        self.density_label = QLabel(f"Сила снегопада: {self.state['snow_density']}")
        layout.addWidget(self.density_label)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimum(0)
        self.slider.setMaximum(MAX_SNOW_DENSITY)
        self.slider.setValue(self.state["snow_density"])
        self.slider.valueChanged.connect(self._on_density)
        layout.addWidget(self.slider)

        layout.addWidget(QLabel("Инструмент:"))
        tool_row = QHBoxLayout()
        self.glove_btn = QPushButton("🧤 Варежка")
        self.glove_btn.setCheckable(True)
        self.glove_btn.setChecked(True)
        self.glove_btn.clicked.connect(lambda: self._set_tool("glove"))
        tool_row.addWidget(self.glove_btn)
        layout.addLayout(tool_row)

        self.score_label = QLabel()
        self.score_label.setObjectName("score")
        layout.addWidget(self.score_label)

        btn_row = QHBoxLayout()
        self.pause_btn = QPushButton("Пауза")
        self.pause_btn.clicked.connect(self._toggle_pause)
        btn_row.addWidget(self.pause_btn)
        clear_btn = QPushButton("Убрать снег")
        clear_btn.clicked.connect(self._clear_snow)
        btn_row.addWidget(clear_btn)
        quit_btn = QPushButton("Выход")
        quit_btn.clicked.connect(QApplication.instance().quit)
        btn_row.addWidget(quit_btn)
        layout.addLayout(btn_row)

        sound_row = QHBoxLayout()
        self.sound_btn = QPushButton("Звук: вкл" if sound.enabled else "Звук: выкл")
        self.sound_btn.clicked.connect(self._toggle_sound)
        sound_row.addWidget(self.sound_btn)
        self.help_btn = QPushButton("Скрыть справку")
        self.help_btn.clicked.connect(self._toggle_help)
        sound_row.addWidget(self.help_btn)
        layout.addLayout(sound_row)

        self.help_label = QLabel(
            "<b>🎮 Что можно делать:</b><br><br>"
            "<b>🧤 Сметать снег</b><br>"
            "Водите мышкой по сугробам у земли или по снегу на ярлыках. "
            "Снег будет разлетаться.<br><br>"
            "<b>⛄ Лепить снеговика</b><br>"
            "Быстро проведите мышкой по снегу у земли — начнёт катиться снежок. "
            "Он растёт, поедая снег. Отпустите мышь — снежок ляжет. "
            "Скатите 3 снежка друг на друга — получится снеговик!<br><br>"
            "<b>❄️ Бросать снежки</b><br>"
            "Зажмите ЛКМ в любом месте и резко дёрните мышкой в нужную сторону, "
            "затем отпустите. Снежок полетит по дуге. Можно сбивать снеговиков "
            "и попадать в <b>золотую звезду-мишень</b>.<br><br>"
            "<b>🎄 Вешать игрушки</b><br>"
            "Кликните ЛКМ по игрушке в коробке (она подсветится), затем кликните "
            "по ёлке, чтобы повесить. Игрушку можно снять и перевесить.<br><br>"
            "<b>⚠️ Важно:</b> клики проходят сквозь снег, так что он не мешает "
            "вам работать за компьютером."
        )
        self.help_label.setObjectName("help")
        self.help_label.setWordWrap(True)
        self.help_label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.help_label)

        self.setLayout(layout)
        self.score_timer = QTimer(self)
        self.score_timer.timeout.connect(self._update_score)
        self.score_timer.start(250)
        self._update_score()

    def _set_tool(self, tool):
        self.state["tool"] = "glove"
        self.glove_btn.setChecked(True)

    def _toggle_help(self):
        visible = self.help_label.isVisible()
        self.help_label.setVisible(not visible)
        self.help_btn.setText("Показать справку" if visible else "Скрыть справку")

    def _on_density(self, v):
        self.state["snow_density"] = v
        self.density_label.setText(f"Сила снегопада: {v}")
        for w in self.windows:
            w.set_density(v)

    def _toggle_pause(self):
        self.state["paused"] = not self.state["paused"]
        self.pause_btn.setText("Продолжить" if self.state["paused"] else "Пауза")

    def _clear_snow(self):
        for w in self.windows:
            w.ground_heights = [0.0] * w.num_cols
            w.stacks.clear()
            w.snowmen.clear()
            w.flying_snowballs.clear()
            w.swept.clear()
            w.fireworks.clear()
            w.rolling_ball = None
            w.snap_target = None
            w.roll_restart = 0.0
            for surf in w.surfaces:
                surf.heights = [0.0] * len(surf.heights)
        self.state["score_snowmen"] = 0
        self.state["score_toys"] = 0
        self.state["score_stars"] = 0
        self.state["thrown_snowballs"] = 0

    def _toggle_sound(self):
        sound.enabled = not sound.enabled
        self.sound_btn.setText("Звук: вкл" if sound.enabled else "Звук: выкл")

    def _update_score(self):
        total_toys = sum(len(w.toys) for w in self.windows)
        self.score_label.setText(
            f"❄️ Снеговиков: {self.state['score_snowmen']}   "
            f"🎄 Игрушек: {self.state['score_toys']}/{total_toys}   "
            f"⭐ Мишеней: {self.state.get('score_stars', 0)}"
        )
        self.pause_btn.setText("Продолжить" if self.state["paused"] else "Пауза")


# ================= Трей =================
class TrayIcon(QSystemTrayIcon):
    def __init__(self, panel, state, app):
        pix = QPixmap(64, 64)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(180, 220, 255), 5))
        painter.drawLine(32, 4, 32, 60)
        painter.drawLine(4, 32, 60, 32)
        painter.drawLine(12, 12, 52, 52)
        painter.drawLine(12, 52, 52, 12)
        painter.end()
        super().__init__(QIcon(pix))
        self.panel = panel
        self.state = state
        self.app = app
        self.setToolTip("Снегопад ❄️")

        self._menu = QMenu()
        act_show = QAction("Показать/скрыть панель", self._menu)
        act_show.triggered.connect(self._toggle_panel)
        self._menu.addAction(act_show)
        self.act_pause = QAction("Пауза", self._menu)
        self.act_pause.triggered.connect(self._toggle_pause)
        self._menu.addAction(self.act_pause)
        act_clear = QAction("Убрать снег", self._menu)
        act_clear.triggered.connect(self.panel._clear_snow)
        self._menu.addAction(act_clear)
        self._menu.addSeparator()
        act_quit = QAction("Выход", self._menu)
        act_quit.triggered.connect(self.app.quit)
        self._menu.addAction(act_quit)
        self._menu.aboutToShow.connect(self._sync_menu)
        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)

    def _sync_menu(self):
        self.act_pause.setText("Продолжить" if self.state["paused"] else "Пауза")

    def _toggle_panel(self):
        self.panel.setVisible(not self.panel.isVisible())
        if self.panel.isVisible():
            self.panel.raise_()
            self.panel.activateWindow()

    def _toggle_pause(self):
        self.panel._toggle_pause()

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_panel()


# ================= main =================
if __name__ == "__main__":
    mutex = kernel32.CreateMutexW(None, False, "SnowfallDesktopOverlay_v4")
    if kernel32.GetLastError() == 183:
        user32.MessageBoxW(0, "Снегопад уже запущен ❄️", "Снегопад", 0x40)
        sys.exit(0)

    app = QApplication(sys.argv)
    app.setApplicationName("Снегопад")
    app.setQuitOnLastWindowClosed(False)

    state = {
        "snow_density": 500,
        "paused": False,
        "score_snowmen": 0,
        "score_toys": 0,
        "score_stars": 0,
        "thrown_snowballs": 0,
        "tool": "glove",
    }

    windows = []
    for screen in app.screens():
        w = FlakeWindow(screen.geometry(), state)
        w.show()
        windows.append(w)

    panel = ControlPanel(windows, state)
    panel.show()

    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = TrayIcon(panel, state, app)
        tray.show()

    sys.exit(app.exec())