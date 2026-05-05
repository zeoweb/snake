import pygame
import sys
import math
import numpy as np
import random
from collections import deque

# ─────────────────────────────────────────
#  НАСТРОЙКИ
# ─────────────────────────────────────────
WIDTH, HEIGHT = 600, 700
GRID_SIZE     = 20
COLS          = WIDTH  // GRID_SIZE
ROWS          = WIDTH  // GRID_SIZE
GAME_AREA     = WIDTH
FPS           = 60

BG_COLOR      = (10, 10, 20)
GRID_COLOR    = (20, 20, 35)
SNAKE_HEAD    = (80,  255, 140)
SNAKE_BODY    = (40,  200, 100)
SNAKE_TAIL    = (15,  100,  50)
FOOD_COLOR    = (255,  70,  90)
BONUS_COLOR   = (255, 210,  40)
TEXT_COLOR    = (220, 220, 255)
DIM_COLOR     = (100, 100, 150)
ACCENT        = (255, 220,  50)
BTN_COLOR     = (28,  28,  50)
BTN_HOVER     = (55,  55, 100)
BTN_BORDER    = (70,  70, 120)
SCORE_BG      = (15,  15,  32)

DIFFICULTY_LABELS = ["Легко", "Средне", "Сложно"]
DIFFICULTY_COLORS = [(80, 200, 120), (255, 200, 60), (255, 80, 100)]
DIFFICULTY_SPEED  = [7, 12, 18]

BONUS_LIFE   = 7.0
BONUS_CHANCE = 0.22

# ─────────────────────────────────────────
#  ИНИЦИАЛИЗАЦИЯ
# ─────────────────────────────────────────
pygame.init()
pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=256)
screen     = pygame.display.set_mode((WIDTH, HEIGHT))
game_surf  = pygame.Surface((WIDTH, HEIGHT))   # рисуем сюда, потом применяем shake
pygame.display.set_caption("Змейка  ✦  AAA Edition")
clock = pygame.time.Clock()

font_title = pygame.font.SysFont("segoeui", 52, bold=True)
font_big   = pygame.font.SysFont("segoeui", 36, bold=True)
font_med   = pygame.font.SysFont("segoeui", 26, bold=True)
font_small = pygame.font.SysFont("segoeui", 20)
font_tiny  = pygame.font.SysFont("segoeui", 15)

# ─────────────────────────────────────────
#  AAA ЗВУКИ  (многослойный синтез)
# ─────────────────────────────────────────
SR = 44100

def adsr(n, a=0.01, d=0.05, s=0.6, r=0.3):
    """ADSR envelope нормированный по длине n."""
    t = np.linspace(0, 1, n)
    env = np.zeros(n)
    a_n = int(a * n); d_n = int(d * n); r_n = int(r * n)
    s_n = n - a_n - d_n - r_n
    if a_n: env[:a_n] = np.linspace(0, 1, a_n)
    if d_n: env[a_n:a_n+d_n] = np.linspace(1, s, d_n)
    if s_n > 0: env[a_n+d_n:a_n+d_n+s_n] = s
    if r_n: env[-r_n:] = np.linspace(s, 0, r_n)
    return env

def sine(f, t):   return np.sin(2*np.pi*f*t)
def square(f, t): return np.sign(np.sin(2*np.pi*f*t))
def saw(f, t):    return 2*(t*f - np.floor(t*f + 0.5))
def noise(n):     return np.random.uniform(-1, 1, n)
def tri(f, t):    return 2*np.abs(2*(t*f - np.floor(t*f + 0.5))) - 1

def make_raw(total_sec, layers):
    """layers = list of (wave_fn или массив, vol)"""
    n   = int(SR * total_sec)
    out = np.zeros(n)
    for wave, vol in layers:
        w = wave if isinstance(wave, np.ndarray) else wave
        if len(w) < n: w = np.pad(w, (0, n-len(w)))
        else:          w = w[:n]
        out += w * vol
    peak = np.max(np.abs(out))
    if peak > 0: out /= peak
    return out

def to_stereo(mono, vol=0.5):
    s = (mono * vol * 32767).astype(np.int16)
    return pygame.sndarray.make_sound(np.column_stack((s, s)))

def layer(freq, dur, wave_fn, env_kwargs=None):
    n = int(SR * dur)
    t = np.linspace(0, dur, n, False)
    w = wave_fn(freq, t)
    env = adsr(n, **(env_kwargs or {}))
    return w * env

# ── Звук поедания обычной еды  (сочный "pop" + гармоник)
def build_eat():
    n  = int(SR * 0.18)
    t  = np.linspace(0, 0.18, n, False)
    f0 = 520
    # основа — синус с pitch-bend вниз
    freq_bend = f0 * np.exp(-t * 4)
    w1 = np.sin(2*np.pi * np.cumsum(freq_bend) / SR)
    # 2-я гармоника
    w2 = np.sin(2*np.pi * np.cumsum(freq_bend * 2) / SR) * 0.4
    # атака — щелчок
    click = noise(int(SR*0.004)) * np.linspace(1,0,int(SR*0.004))
    click = np.pad(click, (0, n - len(click)))
    mix  = (w1 + w2 + click) * adsr(n, a=0.005, d=0.08, s=0.2, r=0.5)
    return to_stereo(mix, 0.55)

# ── Бонус  (арпеджио + shimmer)
def build_bonus():
    notes = [523, 659, 784, 1047]
    seg   = 0.07
    parts = []
    for i, f in enumerate(notes):
        n = int(SR * seg)
        t = np.linspace(0, seg, n, False)
        w = (sine(f, t)*0.6 + sine(f*2, t)*0.25 + tri(f*0.5, t)*0.15)
        w *= adsr(n, a=0.01, d=0.03, s=0.7, r=0.4)
        # небольшой reverb-хвост
        tail = int(SR * 0.04 * (i+1))
        w    = np.pad(w, (0, tail))
        parts.append(w)
    # накладываем с задержкой
    total = sum(len(p) for p in parts)
    out   = np.zeros(total)
    pos   = 0
    for i, p in enumerate(parts):
        delay = int(SR * seg * i * 0.85)
        out[delay:delay+len(p)] += p
    peak = np.max(np.abs(out)) or 1
    return to_stereo(out/peak, 0.55)

# ── Combo  (нарастающий chord)
def build_combo(level):
    # level 1-5, каждый выше и ярче
    base  = 300 + level * 80
    freqs = [base, base*1.25, base*1.5, base*2][:min(level+1, 4)]
    total = 0.22
    n     = int(SR * total)
    t     = np.linspace(0, total, n, False)
    mix   = np.zeros(n)
    for f in freqs:
        mix += sine(f, t) * 0.5 + sine(f*2, t) * 0.15
    mix *= adsr(n, a=0.01, d=0.06, s=0.5, r=0.55)
    peak = np.max(np.abs(mix)) or 1
    return to_stereo(mix/peak, 0.5)

# ── Смерть  (cinematic impact + rumble)
def build_die():
    n  = int(SR * 0.65)
    t  = np.linspace(0, 0.65, n, False)
    # низкий удар
    impact_freq = 80 * np.exp(-t * 5)
    impact = np.sin(2*np.pi * np.cumsum(impact_freq) / SR)
    # шум
    rumble = noise(n) * np.exp(-t * 3) * 0.35
    # pitch-down sweep
    sweep_freq = 400 * np.exp(-t * 8)
    sweep = np.sin(2*np.pi * np.cumsum(sweep_freq) / SR) * 0.5
    mix = (impact + rumble + sweep) * adsr(n, a=0.002, d=0.1, s=0.4, r=0.7)
    peak = np.max(np.abs(mix)) or 1
    return to_stereo(mix/peak, 0.6)

# ── Рекорд  (фанфара)
def build_record():
    seq   = [523, 659, 784, 659, 784, 1047]
    durs  = [0.08, 0.08, 0.12, 0.06, 0.06, 0.22]
    parts = []
    for f, d in zip(seq, durs):
        n = int(SR * d)
        t = np.linspace(0, d, n, False)
        w = sine(f, t)*0.55 + sine(f*2, t)*0.2 + tri(f, t)*0.25
        w *= adsr(n, a=0.01, d=0.04, s=0.75, r=0.35)
        parts.append(w)
    out = np.concatenate(parts)
    peak = np.max(np.abs(out)) or 1
    return to_stereo(out/peak, 0.55)

# ── Клик  (короткий UI-тик)
def build_click():
    n = int(SR * 0.06)
    t = np.linspace(0, 0.06, n, False)
    w = (sine(800, t)*0.5 + noise(n)*0.3) * adsr(n, a=0.003, d=0.04, s=0.1, r=0.5)
    peak = np.max(np.abs(w)) or 1
    return to_stereo(w/peak, 0.3)

# ── Slow-mo вход  (whoosh вниз)
def build_slowmo():
    n = int(SR * 0.25)
    t = np.linspace(0, 0.25, n, False)
    f = 600 * np.exp(-t * 6)
    w = np.sin(2*np.pi * np.cumsum(f) / SR)
    w += noise(n) * 0.15
    w *= adsr(n, a=0.01, d=0.05, s=0.3, r=0.7)
    peak = np.max(np.abs(w)) or 1
    return to_stereo(w/peak, 0.35)

# ── Transition sweep
def build_transition():
    n = int(SR * 0.18)
    t = np.linspace(0, 0.18, n, False)
    f = 200 + 800 * t/0.18
    w = np.sin(2*np.pi * np.cumsum(f) / SR)
    w *= adsr(n, a=0.05, d=0.05, s=0.5, r=0.4)
    peak = np.max(np.abs(w)) or 1
    return to_stereo(w/peak, 0.3)

snd_eat        = build_eat()
snd_bonus      = build_bonus()
snd_die        = build_die()
snd_record     = build_record()
snd_click      = build_click()
snd_slowmo     = build_slowmo()
snd_transition = build_transition()
snd_combo      = [build_combo(i) for i in range(1, 6)]   # 5 уровней

# ─────────────────────────────────────────
#  GLOW УТИЛИТА
# ─────────────────────────────────────────
_glow_cache = {}

def draw_glow(surface, color, cx, cy, radius, alpha=90, layers=3):
    key = (radius, layers)
    if key not in _glow_cache:
        gs = pygame.Surface((radius*2*layers, radius*2*layers), pygame.SRCALPHA)
        _glow_cache[key] = gs
    gs = _glow_cache[key].copy()
    gs.fill((0,0,0,0))
    for i in range(layers, 0, -1):
        r = radius * i
        a = alpha // (layers - i + 1)
        pygame.draw.circle(gs, (*color, a), (gs.get_width()//2, gs.get_height()//2), r)
    surface.blit(gs, (cx - gs.get_width()//2, cy - gs.get_height()//2),
                 special_flags=pygame.BLEND_RGBA_ADD)

# ─────────────────────────────────────────
#  СЛЕД ЗМЕЙКИ
# ─────────────────────────────────────────
class TrailSegment:
    def __init__(self, x, y, color):
        self.x, self.y = x, y
        self.life      = 1.0
        self.color     = color

    def update(self, dt):
        self.life -= dt * 2.8

    @property
    def alive(self): return self.life > 0

    def draw(self, surface):
        alpha = max(0, self.life)
        size  = max(1, int(GRID_SIZE * 0.35 * alpha))
        c = tuple(int(ch * alpha * 0.5) for ch in self.color)
        pygame.draw.circle(surface, c,
                           (self.x * GRID_SIZE + GRID_SIZE//2,
                            self.y * GRID_SIZE + GRID_SIZE//2), size)

trail = []

# ─────────────────────────────────────────
#  ЧАСТИЦЫ
# ─────────────────────────────────────────
class Particle:
    def __init__(self, x, y, color, speed_mul=1.0):
        angle = random.uniform(0, 2*math.pi)
        speed = random.uniform(1.5, 6.0) * speed_mul
        self.x, self.y   = float(x), float(y)
        self.vx           = math.cos(angle)*speed
        self.vy           = math.sin(angle)*speed - random.uniform(0.5, 2.0)
        self.life         = random.uniform(0.5, 1.1)
        self.max_life     = self.life
        self.size         = random.randint(3, 8)
        r = min(255, color[0]+random.randint(-30,30))
        g = min(255, color[1]+random.randint(-30,30))
        b = min(255, color[2]+random.randint(-30,30))
        self.color        = (max(0,r), max(0,g), max(0,b))
        self.shape        = random.choice(["circle","spark","ring"])

    def update(self, dt):
        self.x += self.vx; self.y += self.vy
        self.vy += 0.18;   self.vx *= 0.97
        self.life -= dt

    @property
    def alive(self): return self.life > 0

    def draw(self, surface):
        a    = max(0.0, self.life / self.max_life)
        size = max(1, int(self.size * a))
        c    = tuple(int(ch * a) for ch in self.color)
        ix, iy = int(self.x), int(self.y)
        if self.shape == "circle":
            pygame.draw.circle(surface, c, (ix, iy), size)
        elif self.shape == "spark":
            ex = int(self.x + self.vx*3); ey = int(self.y + self.vy*3)
            pygame.draw.line(surface, c, (ix, iy), (ex, ey), max(1, size//2))
        else:
            if size > 1:
                pygame.draw.circle(surface, c, (ix, iy), size, max(1, size//3))

particles = []

def spawn_particles(px, py, color, count=30, speed_mul=1.0):
    for _ in range(count):
        particles.append(Particle(px, py, color, speed_mul))

def update_and_draw_particles(surface, dt):
    for p in particles[:]:
        p.update(dt); p.draw(surface)
        if not p.alive: particles.remove(p)

# ─────────────────────────────────────────
#  ЭКРАННОЕ ТРЯСКА
# ─────────────────────────────────────────
shake_timer     = 0.0
shake_intensity = 0.0

def trigger_shake(intensity=8.0, duration=0.35):
    global shake_timer, shake_intensity
    shake_intensity = intensity
    shake_timer     = duration

def get_shake_offset():
    if shake_timer <= 0: return 0, 0
    t   = shake_timer / 0.35
    mag = shake_intensity * t
    return (random.randint(-int(mag), int(mag)),
            random.randint(-int(mag), int(mag)))

# ─────────────────────────────────────────
#  SLOW MOTION
# ─────────────────────────────────────────
slow_timer    = 0.0
SLOW_DURATION = 2.5
SLOW_FACTOR   = 0.35    # скорость времени в слоу-мо

def trigger_slow():
    global slow_timer
    slow_timer = SLOW_DURATION
    snd_slowmo.play()

# ─────────────────────────────────────────
#  COMBO СИСТЕМА
# ─────────────────────────────────────────
combo         = 0
combo_timer   = 0.0
COMBO_WINDOW  = 3.5      # секунд до сброса комбо
combo_popups  = []        # [(text, x, y, timer, color)]

def register_eat(px, py, is_bonus=False):
    global combo, combo_timer, score
    combo      += 1
    combo_timer = COMBO_WINDOW
    pts         = (3 if is_bonus else 1) * max(1, combo // 2)
    score      += pts

    # popup текст
    color = BONUS_COLOR if is_bonus else SNAKE_HEAD
    label = f"+{pts}" if combo < 3 else f"COMBO x{combo}  +{pts}"
    if combo >= 2:
        color = BONUS_COLOR
    combo_popups.append([label, px, py - 10, 1.0, color])

    # звук комбо
    lvl = min(combo - 1, 4)
    if combo >= 2:
        snd_combo[lvl].play()
    elif is_bonus:
        snd_bonus.play()
    else:
        snd_eat.play()

def update_combo(dt):
    global combo, combo_timer
    if combo_timer > 0:
        combo_timer -= dt
        if combo_timer <= 0:
            combo = 0

def draw_combo_popups(surface):
    for popup in combo_popups[:]:
        popup[3] -= dt * 1.8
        popup[2] -= dt * 38
        if popup[3] <= 0:
            combo_popups.remove(popup); continue
        a    = max(0, popup[3])
        col  = tuple(int(c * a) for c in popup[4])
        fnt  = font_med if "COMBO" in popup[0] else font_small
        txt  = fnt.render(popup[0], True, col)
        surface.blit(txt, (int(popup[1]) - txt.get_width()//2, int(popup[2])))

# ─────────────────────────────────────────
#  ПЕРЕХОДЫ
# ─────────────────────────────────────────
trans_alpha   = 0
trans_dir     = 0      # +1 = fade in (темнеет), -1 = fade out (светлеет)
trans_speed   = 420    # альфа / сек
trans_cb      = None   # callback после fade-out

def start_transition(callback):
    global trans_alpha, trans_dir, trans_cb
    trans_alpha = 0
    trans_dir   = 1
    trans_cb    = callback
    snd_transition.play()

def update_transition(dt):
    global trans_alpha, trans_dir, trans_cb, scene
    if trans_dir == 0: return
    trans_alpha += trans_dir * trans_speed * dt
    if trans_dir == 1 and trans_alpha >= 255:
        trans_alpha = 255
        if trans_cb:
            trans_cb()
            trans_cb = None
        trans_dir = -1
    elif trans_dir == -1 and trans_alpha <= 0:
        trans_alpha = 0
        trans_dir   = 0

def draw_transition(surface):
    if trans_alpha <= 0: return
    ov = pygame.Surface((WIDTH, HEIGHT))
    ov.set_alpha(int(trans_alpha))
    ov.fill((5, 5, 15))
    surface.blit(ov, (0, 0))

# ─────────────────────────────────────────
#  ПЛАВАЮЩИЕ СИМВОЛЫ МЕНЮ
# ─────────────────────────────────────────
class MenuSymbol:
    def __init__(self, start=False):
        self.x   = random.randint(10, WIDTH-10)
        self.y   = random.randint(0, HEIGHT) if start else HEIGHT + 20
        self.vy  = random.uniform(-0.25, -0.8)
        self.sym = random.choice(["○","●","◆","▲","~","≈","✦","◇"])
        self.col = random.choice([(18,48,28),(12,28,48),(35,18,38)])
        self.size = random.randint(12, 26)
        self.fnt  = pygame.font.SysFont("segoeui", self.size, bold=True)
        self.alpha = random.uniform(0.4, 1.0)

    def update(self):
        self.y += self.vy
        if self.y < -40: self.__init__()

    def draw(self, surf):
        c = tuple(int(v * self.alpha) for v in self.col)
        t = self.fnt.render(self.sym, True, c)
        surf.blit(t, (self.x, int(self.y)))

menu_symbols = [MenuSymbol(start=True) for _ in range(30)]

# ─────────────────────────────────────────
#  СОСТОЯНИЕ
# ─────────────────────────────────────────
scene      = "menu"
difficulty = 1
high_score = 0
new_record = False

snake         = deque()
direction     = (1, 0)
next_dir      = (1, 0)
food          = None
bonus_food    = None
bonus_timer   = 0.0
score         = 0
game_over     = False
move_timer    = 0.0
move_interval = 1.0 / DIFFICULTY_SPEED[1]
flash_timer   = 0.0
FLASH_DUR     = 0.10

# ─────────────────────────────────────────
#  UI УТИЛИТЫ
# ─────────────────────────────────────────
def draw_btn(surf, text, x, y, w, h, bg=None, border=None, fnt=None):
    mx, my = pygame.mouse.get_pos()
    hover  = x <= mx <= x+w and y <= my <= y+h
    _bg    = bg     if bg     else (BTN_HOVER if hover else BTN_COLOR)
    _brd   = border if border else BTN_BORDER
    _fnt   = fnt    if fnt    else font_small
    pygame.draw.rect(surf, _bg,  (x, y, w, h), border_radius=12)
    pygame.draw.rect(surf, _brd, (x, y, w, h), 2, border_radius=12)
    t = _fnt.render(text, True, TEXT_COLOR)
    surf.blit(t, (x+w//2-t.get_width()//2, y+h//2-t.get_height()//2))

def hit(x, y, w, h):
    mx, my = pygame.mouse.get_pos()
    return x <= mx <= x+w and y <= my <= y+h

def centered(surf, text, fnt, color, cy):
    s = fnt.render(text, True, color)
    surf.blit(s, (WIDTH//2 - s.get_width()//2, cy))

def separator(surf, cy):
    pygame.draw.line(surf, (40,40,65), (WIDTH//2-140, cy), (WIDTH//2+140, cy), 1)

# ─────────────────────────────────────────
#  ИГРОВАЯ ЛОГИКА
# ─────────────────────────────────────────
def random_free_cell():
    occupied = set(snake)
    if food:       occupied.add(food)
    if bonus_food: occupied.add(bonus_food)
    free = [(c,r) for c in range(COLS) for r in range(ROWS) if (c,r) not in occupied]
    return random.choice(free) if free else None

def reset_game():
    global snake, direction, next_dir, food, bonus_food, bonus_timer
    global score, game_over, move_timer, move_interval, new_record
    global combo, combo_timer, slow_timer, shake_timer, flash_timer
    move_interval = 1.0 / DIFFICULTY_SPEED[difficulty]
    cx, cy = COLS//2, ROWS//2
    snake  = deque([(cx-i, cy) for i in range(4)])
    direction = (1, 0); next_dir = (1, 0)
    food      = random_free_cell()
    bonus_food = None; bonus_timer = 0.0
    score = 0; game_over = False; move_timer = 0.0
    new_record = False; combo = 0; combo_timer = 0.0
    slow_timer = 0.0; shake_timer = 0.0; flash_timer = 0.0
    particles.clear(); trail.clear(); combo_popups.clear()

# ─────────────────────────────────────────
#  ОТРИСОВКА ИГРЫ
# ─────────────────────────────────────────
def draw_grid(surf):
    for x in range(0, WIDTH+1, GRID_SIZE):
        pygame.draw.line(surf, GRID_COLOR, (x, 0), (x, GAME_AREA), 1)
    for y in range(0, GAME_AREA+1, GRID_SIZE):
        pygame.draw.line(surf, GRID_COLOR, (0, y), (WIDTH, y), 1)

def draw_food_glow(surf):
    if not food: return
    fx = food[0]*GRID_SIZE + GRID_SIZE//2
    fy = food[1]*GRID_SIZE + GRID_SIZE//2
    t  = pygame.time.get_ticks() / 1000
    pulse = 0.65 + 0.35 * math.sin(t * 4.5)
    r     = int(GRID_SIZE * 0.42 * pulse)

    # Многослойный glow
    draw_glow(surf, FOOD_COLOR, fx, fy, r+10, alpha=50, layers=3)
    draw_glow(surf, FOOD_COLOR, fx, fy, r+5,  alpha=80, layers=2)
    pygame.draw.circle(surf, FOOD_COLOR, (fx, fy), r)
    # блик
    pygame.draw.circle(surf, (255, 180, 190), (fx-2, fy-2), max(1, r//3))

def draw_bonus_glow(surf):
    if not bonus_food: return
    bx = bonus_food[0]*GRID_SIZE + GRID_SIZE//2
    by = bonus_food[1]*GRID_SIZE + GRID_SIZE//2
    t  = pygame.time.get_ticks() / 1000
    pulse = 0.7 + 0.3 * math.sin(t * 6)
    r     = int(GRID_SIZE * 0.48 * pulse)

    draw_glow(surf, BONUS_COLOR, bx, by, r+14, alpha=60, layers=4)
    # звезда
    pts = []
    for k in range(8):
        angle = math.pi/4 * k - math.pi/2 + t * 1.2
        rad   = r if k%2==0 else r*0.45
        pts.append((bx + math.cos(angle)*rad, by + math.sin(angle)*rad))
    pygame.draw.polygon(surf, BONUS_COLOR, pts)
    pygame.draw.polygon(surf, (255,255,200), pts, 1)
    # таймер-дуга
    frac     = bonus_timer / BONUS_LIFE
    arc_rect = (bx-r-6, by-r-6, (r+6)*2, (r+6)*2)
    if frac > 0:
        pygame.draw.arc(surf, (255,255,100), arc_rect,
                        -math.pi/2, -math.pi/2 + 2*math.pi*frac, 2)

def draw_trail(surf):
    for seg in trail:
        seg.update(dt)
        seg.draw(surf)
    # убираем мёртвые
    for seg in trail[:]:
        if not seg.alive: trail.remove(seg)

def draw_snake(surf):
    length = len(snake)
    for i, (cx, cy) in enumerate(snake):
        rx = cx*GRID_SIZE; ry = cy*GRID_SIZE
        t_norm = i / max(1, length-1)
        r = int(SNAKE_HEAD[0]*(1-t_norm) + SNAKE_TAIL[0]*t_norm)
        g = int(SNAKE_HEAD[1]*(1-t_norm) + SNAKE_TAIL[1]*t_norm)
        b = int(SNAKE_HEAD[2]*(1-t_norm) + SNAKE_TAIL[2]*t_norm)
        color = (r, g, b)
        margin = 2 if i > 0 else 1
        rect   = (rx+margin, ry+margin, GRID_SIZE-margin*2, GRID_SIZE-margin*2)

        if i == 0:
            # Glow головы
            draw_glow(surf, SNAKE_HEAD,
                      rx+GRID_SIZE//2, ry+GRID_SIZE//2,
                      GRID_SIZE//2+4, alpha=55, layers=2)
            pygame.draw.rect(surf, SNAKE_HEAD, rect, border_radius=5)
            # Глаза
            dx, dy = direction
            ex = rx+GRID_SIZE//2 + dx*4
            ey = ry+GRID_SIZE//2 + dy*4
            px, py2 = -dy, dx
            pygame.draw.circle(surf, BG_COLOR, (ex+px*3, ey+py2*3), 3)
            pygame.draw.circle(surf, BG_COLOR, (ex-px*3, ey-py2*3), 3)
            pygame.draw.circle(surf, ACCENT,   (ex+px*3, ey+py2*3), 1)
            pygame.draw.circle(surf, ACCENT,   (ex-px*3, ey-py2*3), 1)
        else:
            pygame.draw.rect(surf, color, rect, border_radius=4)

def draw_slowmo_vignette(surf):
    """Синяя виньетка при slow-mo"""
    if slow_timer <= 0: return
    frac = min(1.0, slow_timer / SLOW_DURATION)
    size = 120
    vig  = pygame.Surface((WIDTH, GAME_AREA), pygame.SRCALPHA)
    # края
    for edge_w in range(size, 0, -8):
        a = int(40 * (1 - edge_w/size) * frac)
        pygame.draw.rect(vig, (40, 80, 255, a), (0, 0, edge_w, GAME_AREA))
        pygame.draw.rect(vig, (40, 80, 255, a), (WIDTH-edge_w, 0, edge_w, GAME_AREA))
        pygame.draw.rect(vig, (40, 80, 255, a), (0, 0, WIDTH, edge_w))
        pygame.draw.rect(vig, (40, 80, 255, a), (0, GAME_AREA-edge_w, WIDTH, edge_w))
    surf.blit(vig, (0, 0))
    # текст
    lbl = font_tiny.render("SLOW MOTION", True, (80, 140, 255, int(200*frac)))
    surf.blit(lbl, (WIDTH//2 - lbl.get_width()//2, 8))

def draw_combo_bar(surf):
    if combo < 2: return
    bar_w = min(combo * 30, 220)
    bar_x = WIDTH//2 - bar_w//2
    bar_y = GAME_AREA - 28
    pygame.draw.rect(surf, (30,30,60), (bar_x-2, bar_y-2, 224, 16), border_radius=6)
    col = DIFFICULTY_COLORS[min(combo-2, 2)]
    pygame.draw.rect(surf, col, (bar_x, bar_y, bar_w, 12), border_radius=5)
    lbl = font_tiny.render(f"COMBO  x{combo}", True, col)
    surf.blit(lbl, (WIDTH//2 - lbl.get_width()//2, bar_y - 16))

def draw_game(surf):
    surf.fill(BG_COLOR)
    draw_grid(surf)
    draw_trail(surf)
    draw_food_glow(surf)
    draw_bonus_glow(surf)
    draw_snake(surf)
    update_and_draw_particles(surf, dt)
    draw_combo_popups(surf)
    draw_slowmo_vignette(surf)
    draw_combo_bar(surf)

    # Flash при поедании
    if flash_timer > 0:
        fl = pygame.Surface((WIDTH, GAME_AREA), pygame.SRCALPHA)
        fl.fill((80, 255, 140, int(60 * flash_timer / FLASH_DUR)))
        surf.blit(fl, (0, 0))

    # Граница
    pygame.draw.rect(surf, (45,45,75), (0, 0, WIDTH, GAME_AREA), 2)

    # ── HUD ──
    pygame.draw.rect(surf, SCORE_BG, (0, GAME_AREA, WIDTH, HEIGHT-GAME_AREA))
    pygame.draw.line(surf, (45,45,75), (0, GAME_AREA), (WIDTH, GAME_AREA), 2)

    sc_t = font_med.render(f"Счёт: {score}", True, SNAKE_HEAD)
    hi_t = font_med.render(f"Рекорд: {high_score}", True, ACCENT)
    surf.blit(sc_t, (20, GAME_AREA+10))
    surf.blit(hi_t, (WIDTH-hi_t.get_width()-20, GAME_AREA+10))

    dlbl  = DIFFICULTY_LABELS[difficulty]
    dcol  = DIFFICULTY_COLORS[difficulty]
    badge = font_tiny.render(f"Уровень: {dlbl}", True, dcol)
    surf.blit(badge, (WIDTH//2-badge.get_width()//2, GAME_AREA+14))

    # Слоу-мо кнопка (пробел)
    slow_lbl = font_tiny.render("ПРОБЕЛ — slow-mo", True,
                                (60,100,200) if slow_timer > 0 else (50,50,90))
    surf.blit(slow_lbl, (WIDTH//2-slow_lbl.get_width()//2, GAME_AREA+30))

    if game_over:
        overlay = pygame.Surface((WIDTH, GAME_AREA), pygame.SRCALPHA)
        overlay.fill((5, 5, 18, 195))
        surf.blit(overlay, (0,0))
        msg = "НОВЫЙ РЕКОРД! 🏆" if new_record else "ИГРА ОКОНЧЕНА"
        col = ACCENT if new_record else (255,80,100)
        centered(surf, msg, font_big, col, GAME_AREA//2-65)
        centered(surf, f"Счёт: {score}", font_med, TEXT_COLOR, GAME_AREA//2-18)
        centered(surf, "Enter — снова    Esc — меню", font_tiny, DIM_COLOR, GAME_AREA//2+22)
        draw_btn(surf, "Ещё раз", WIDTH//2-175, GAME_AREA//2+55, 155, 40)
        draw_btn(surf, "Меню",    WIDTH//2+20,  GAME_AREA//2+55, 155, 40)
    else:
        draw_btn(surf, "Меню", WIDTH//2-55, GAME_AREA+52, 110, 30)

# ─────────────────────────────────────────
#  ОТРИСОВКА МЕНЮ
# ─────────────────────────────────────────
M_TITLE_Y  = 48;  M_SUB_Y   = 108
M_SEP1_Y   = 152; M_HOW_Y   = 166
M_SEP2_Y   = 218; M_DIFF_LBL = 232
M_DIFF_Y   = 260; M_SEP3_Y  = 320
M_PLAY_Y   = 348; M_HI_Y    = 438
M_VER_Y    = HEIGHT - 22

DIFF_W, DIFF_H = 152, 44
PLAY_W, PLAY_H = 250, 58
DX = WIDTH//2 - (DIFF_W*3+16)//2
PX = WIDTH//2 - PLAY_W//2

def draw_menu(surf):
    surf.fill(BG_COLOR)
    for s in menu_symbols:
        s.update(); s.draw(surf)

    centered(surf, "З М Е Й К А", font_title, SNAKE_HEAD, M_TITLE_Y)
    centered(surf, "Съешь всё. Не врежься.", font_small, DIM_COLOR, M_SUB_Y)
    separator(surf, M_SEP1_Y)
    centered(surf, "КАК ИГРАТЬ", font_tiny, DIM_COLOR, M_HOW_Y)
    how = font_tiny.render(
        "WASD / стрелки  •  ПРОБЕЛ — slow-mo  •  Стены убивают  •  ⭐ x3 очка",
        True, (55,80,60))
    surf.blit(how, (WIDTH//2-how.get_width()//2, M_HOW_Y+18))

    separator(surf, M_SEP2_Y)
    centered(surf, "СЛОЖНОСТЬ", font_tiny, DIM_COLOR, M_DIFF_LBL)
    for i, lbl in enumerate(DIFFICULTY_LABELS):
        active = difficulty == i
        bg  = tuple(min(255, c//3) for c in DIFFICULTY_COLORS[i]) if active else BTN_COLOR
        brd = DIFFICULTY_COLORS[i] if active else BTN_BORDER
        draw_btn(surf, lbl, DX+i*(DIFF_W+8), M_DIFF_Y, DIFF_W, DIFF_H, bg, brd, font_small)

    separator(surf, M_SEP3_Y)
    draw_btn(surf, "ИГРАТЬ", PX, M_PLAY_Y, PLAY_W, PLAY_H, (18,55,30), (75,195,110), font_big)

    if high_score > 0:
        hi_s = font_med.render(f"🏆  Рекорд: {high_score}", True, ACCENT)
        surf.blit(hi_s, (WIDTH//2-hi_s.get_width()//2, M_HI_Y))

    ver = font_tiny.render("v2.0  AAA Edition  •  pygame", True, (38,38,60))
    surf.blit(ver, (WIDTH//2-ver.get_width()//2, M_VER_Y))

# ─────────────────────────────────────────
#  ГЛАВНЫЙ ЦИКЛ
# ─────────────────────────────────────────
reset_game()
dt = 0.0

while True:
    raw_dt = clock.tick(FPS) / 1000.0

    # Slow-motion модифицирует dt
    if slow_timer > 0:
        slow_timer -= raw_dt
        if slow_timer < 0: slow_timer = 0
        dt = raw_dt * SLOW_FACTOR
    else:
        dt = raw_dt

    # Тряска
    if shake_timer > 0:
        shake_timer -= raw_dt

    update_transition(raw_dt)

    # ══ МЕНЮ ══
    if scene == "menu":
        draw_menu(game_surf)
        draw_transition(game_surf)
        screen.blit(game_surf, (0, 0))
        pygame.display.flip()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            if event.type == pygame.MOUSEBUTTONDOWN:
                for i in range(3):
                    if hit(DX+i*(DIFF_W+8), M_DIFF_Y, DIFF_W, DIFF_H):
                        difficulty = i; snd_click.play()
                if hit(PX, M_PLAY_Y, PLAY_W, PLAY_H):
                    def _go_game():
                        global scene
                        reset_game(); scene = "game"
                    start_transition(_go_game)
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_RETURN:
                    def _go_game2():
                        global scene
                        reset_game(); scene = "game"
                    start_transition(_go_game2)
        continue

    # ══ ИГРА ══
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            pygame.quit(); sys.exit()

        if event.type == pygame.KEYDOWN:
            if game_over:
                if event.key == pygame.K_RETURN:
                    reset_game()
                elif event.key == pygame.K_ESCAPE:
                    def _go_menu():
                        global scene
                        reset_game(); scene = "menu"
                    start_transition(_go_menu)
            else:
                if event.key in (pygame.K_UP,    pygame.K_w) and direction != (0, 1):  next_dir = (0,-1)
                if event.key in (pygame.K_DOWN,  pygame.K_s) and direction != (0,-1):  next_dir = (0, 1)
                if event.key in (pygame.K_LEFT,  pygame.K_a) and direction != (1, 0):  next_dir = (-1,0)
                if event.key in (pygame.K_RIGHT, pygame.K_d) and direction != (-1,0):  next_dir = (1, 0)
                if event.key == pygame.K_SPACE and slow_timer <= 0:
                    trigger_slow()
                if event.key == pygame.K_ESCAPE:
                    def _go_menu2():
                        global scene
                        reset_game(); scene = "menu"
                    start_transition(_go_menu2)

        if event.type == pygame.MOUSEBUTTONDOWN:
            if game_over:
                if hit(WIDTH//2-175, GAME_AREA//2+55, 155, 40):
                    reset_game(); snd_click.play()
                if hit(WIDTH//2+20, GAME_AREA//2+55, 155, 40):
                    def _go_menu3():
                        global scene
                        reset_game(); scene = "menu"
                    start_transition(_go_menu3)
            else:
                if hit(WIDTH//2-55, GAME_AREA+52, 110, 30):
                    def _go_menu4():
                        global scene
                        reset_game(); scene = "menu"
                    start_transition(_go_menu4)

    if not game_over:
        if flash_timer > 0: flash_timer -= raw_dt
        update_combo(dt)

        if bonus_food:
            bonus_timer -= dt
            if bonus_timer <= 0: bonus_food = None

        move_timer += dt
        if move_timer >= move_interval:
            move_timer -= move_interval
            direction   = next_dir
            head        = snake[0]
            nx = head[0] + direction[0]
            ny = head[1] + direction[1]

            # Добавляем след
            trail.append(TrailSegment(head[0], head[1], SNAKE_HEAD))

            # Стена
            if nx < 0 or nx >= COLS or ny < 0 or ny >= ROWS:
                game_over = True
                trigger_shake(10.0, 0.5)
                snd_die.play()
                for _ in range(3):
                    spawn_particles(head[0]*GRID_SIZE+GRID_SIZE//2,
                                    head[1]*GRID_SIZE+GRID_SIZE//2,
                                    FOOD_COLOR, 25, 1.3)
            # Сам себя
            elif (nx, ny) in snake:
                game_over = True
                trigger_shake(8.0, 0.4)
                snd_die.play()
                spawn_particles(head[0]*GRID_SIZE+GRID_SIZE//2,
                                head[1]*GRID_SIZE+GRID_SIZE//2,
                                FOOD_COLOR, 50, 1.2)
            else:
                snake.appendleft((nx, ny))
                ate = False
                px  = nx*GRID_SIZE + GRID_SIZE//2
                py  = ny*GRID_SIZE + GRID_SIZE//2

                if (nx, ny) == food:
                    ate = True
                    flash_timer = FLASH_DUR
                    register_eat(px, py, is_bonus=False)
                    spawn_particles(px, py, FOOD_COLOR, 18)
                    trigger_shake(2.5, 0.12)
                    food = random_free_cell()
                    if not bonus_food and random.random() < BONUS_CHANCE:
                        bonus_food  = random_free_cell()
                        bonus_timer = BONUS_LIFE

                elif bonus_food and (nx, ny) == bonus_food:
                    ate = True
                    flash_timer = FLASH_DUR
                    register_eat(px, py, is_bonus=True)
                    spawn_particles(px, py, BONUS_COLOR, 55, 1.4)
                    trigger_shake(4.0, 0.2)
                    bonus_food = None

                if not ate:
                    snake.pop()

                if score > high_score:
                    if not new_record:
                        snd_record.play()
                        new_record = True
                    high_score = score

    draw_game(game_surf)
    draw_transition(game_surf)

    # Применяем тряску
    ox, oy = get_shake_offset()
    screen.fill(BG_COLOR)
    screen.blit(game_surf, (ox, oy))
    pygame.display.flip()