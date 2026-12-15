"""Console look for the flash tool: logo, colours, boxes, progress bars (same style as tools\\build.py).
Falls back to plain ASCII when the console cannot show Unicode, and to no colours when
NO_COLOR is set or the output is not a console."""
import os, sys, re

TTY = sys.stdout.isatty()
if os.name == 'nt':
    os.system('')                                   # enable ANSI colours in the Windows console
COLOR = TTY and not os.environ.get('NO_COLOR')


def _c(code):
    return (lambda s: f'\033[{code}m{s}\033[0m') if COLOR else (lambda s: s)


CYAN, GREEN, RED, YEL, DIM, BOLD = (_c(x) for x in ('96', '92', '91', '93', '90', '1'))


def _can(s):
    try:
        s.encode(sys.stdout.encoding or 'ascii')
        return True
    except Exception:
        return False


UNI = _can('█╗╔═║╝╚░✔✘─│┌┐└┘·')
TICK, CROSS, WARN = ('✔', '✘', '!') if UNI else ('OK', 'X', '!')
H, V, TL, TR, BL, BR, ML, MR = ('─', '│', '┌', '┐', '└', '┘', '├', '┤') if UNI else ('-', '|', '+', '+', '+', '+', '+', '+')
DOT = '·' if UNI else '-'

LOGO_UNI = r'''
      ██╗██╗         ███████╗██╗    ██╗
      ██║██║         ██╔════╝██║    ██║
      ██║██║         █████╗  ██║ █╗ ██║
 ██   ██║██║         ██╔══╝  ██║███╗██║
 ╚█████╔╝███████╗    ██║     ╚███╔███╔╝
  ╚════╝ ╚══════╝    ╚═╝      ╚══╝╚══╝ '''
LOGO_ASCII = r'''
      _ _        _______        __
     | | |      |  ___\ \      / /
  _  | | |      | |_   \ \ /\ / /
 | |_| | |___   |  _|   \ V  V /
  \___/|_____|  |_|      \_/\_/   '''

W = 56                                              # inner width of boxes
_ANSI = re.compile(r'\033\[[0-9;]*m')


def vlen(s):
    return len(_ANSI.sub('', s))


def clear():
    if TTY:
        os.system('cls' if os.name == 'nt' else 'clear')


def banner(title, subtitle):
    print(CYAN(LOGO_UNI if UNI else LOGO_ASCII))
    print(BOLD(f'  {title}') + DIM(f'  {DOT}  {subtitle}'))
    print()


def box_top(title=''):
    t = f' {title} ' if title else ''
    return '  ' + CYAN(TL + H * 2) + BOLD(t) + CYAN(H * (W - 2 - len(t)) + TR)


def box_mid():
    return '  ' + CYAN(ML + H * W + MR)


def box_bot():
    return '  ' + CYAN(BL + H * W + BR)


def box_row(text=''):
    pad = W - 2 - vlen(text)
    if pad < 0:                                     # too long: cut, keep colours simple
        text = _ANSI.sub('', text)[:W - 5] + '...'
        pad = W - 2 - len(text)
    return '  ' + CYAN(V) + '  ' + text + ' ' * pad + CYAN(V)


def ok(msg):
    print(f'  {GREEN(TICK)} {msg}')


def err(msg):
    print(f'  {RED(CROSS)} {RED(msg)}')


def warn(msg):
    print(f'  {YEL(WARN)} {YEL(msg)}')


def info(msg):
    print(f'  {DIM(msg)}')


def step(n, total, title):
    print(f'\n  {CYAN(f"[{n}/{total}]")} {BOLD(title)}')


def result_box(good, lines):
    col = GREEN if good else RED
    title = ' SUCCESS ' if good else ' FAILED '
    print()
    print('  ' + col(TL + H * 3) + col(BOLD(title)) + col(H * (W - 3 - len(title)) + TR))
    for l in lines:
        pad = max(0, W - 2 - vlen(l))
        print('  ' + col(V) + '  ' + l + ' ' * pad + col(V))
    print('  ' + col(BL + H * W + BR))


def bar_args(desc):
    """Keyword arguments for tqdm: green bar, aligned label."""
    a = dict(desc=f'  {desc:<11}', unit='B', unit_scale=True, unit_divisor=1024,
             bar_format='{desc}|{bar:34}| {percentage:3.0f}%  {n_fmt}/{total_fmt}  {rate_fmt}',
             ascii=not UNI, dynamic_ncols=False)
    if COLOR:
        a['colour'] = 'green'
    return a
