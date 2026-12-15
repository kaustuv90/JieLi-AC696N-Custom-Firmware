"""Firmware builder for JieLi BR25 (AC696N) - run by build_fw.bat.

Checks the inputs, compiles the SDK (with a live progress bar), checks the result and packs
release\\fw.bin from your input\\backup.bin and input\\tones\\*.msbc.
Full compiler output goes to build.log. Set NO_COLOR=1 for plain output.
"""
import os, re, subprocess, sys, threading, time, queue, warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SDK = os.path.join(ROOT, 'sdk')
LOG = os.path.join(ROOT, 'build.log')
BACKUP = os.path.join(ROOT, 'input', 'backup.bin')
TONES = os.path.join(ROOT, 'input', 'tones')
RELEASE = os.path.join(ROOT, 'release')
OUT = os.path.join(RELEASE, 'fw.bin')
JL = os.path.join(ROOT, 'toolchain', 'JL')
MAKE = os.path.join(ROOT, 'toolchain', 'make', 'mingw32-make.exe')
TOOLS = os.path.join(SDK, 'cpu', 'br25', 'tools')
APP = os.path.join(TOOLS, 'app.bin')
ISD = os.path.join(TOOLS, 'soundbox', 'standard_2m_flash', 'jl_isd.bin')

# ------------------------------------------------------------------ look and feel
TTY = sys.stdout.isatty()
if os.name == 'nt':
    os.system('')                                   # enables ANSI colours in the Windows console
COLOR = TTY and not os.environ.get('NO_COLOR')


def _c(code):
    return (lambda s: f'\033[{code}m{s}\033[0m') if COLOR else (lambda s: s)


CYAN, BLUE, GREEN, RED, YEL, DIM, BOLD = (_c(x) for x in ('96', '94', '92', '91', '93', '90', '1'))


def _can(s):
    try:
        s.encode(sys.stdout.encoding or 'ascii')
        return True
    except Exception:
        return False


UNI = _can('█╗╔═║╝╚░⠋✔✘─│┌┐└┘')
TICK, CROSS = ('✔', '✘') if UNI else ('OK', 'X')
FULL, EMPTY = ('█', '░') if UNI else ('#', '-')
SPIN = '|/-\\'                                      # every console font has these

BANNER_UNI = r'''
      ██╗██╗         ███████╗██╗    ██╗
      ██║██║         ██╔════╝██║    ██║
      ██║██║         █████╗  ██║ █╗ ██║
 ██   ██║██║         ██╔══╝  ██║███╗██║
 ╚█████╔╝███████╗    ██║     ╚███╔███╔╝
  ╚════╝ ╚══════╝    ╚═╝      ╚══╝╚══╝ '''
BANNER_ASCII = r'''
      _ _        _______        __
     | | |      |  ___\ \      / /
  _  | | |      | |_   \ \ /\ / /
 | |_| | |___   |  _|   \ V  V /
  \___/|_____|  |_|      \_/\_/   '''


def banner():
    print(CYAN(BANNER_UNI if UNI else BANNER_ASCII))
    print(BOLD('  JieLi Firmware Builder') + DIM('  ·  AC696N (BR25)' if UNI else '  -  AC696N (BR25)'))
    print(DIM('  ' + ('─' if UNI else '-') * 52))
    print()


def step(n, total, title):
    print(f' {CYAN(f"[{n}/{total}]")} {BOLD(title)}')


def ok(msg):
    print(f'      {GREEN(TICK)} {msg}')


def note(msg):
    print(f'      {DIM(msg)}')


class Fail(Exception):
    pass


def fail(msg, *hints):
    print(f'\n      {RED(CROSS)} {RED(BOLD(msg))}')
    for h in hints:
        print(f'        {h}')
    raise Fail()


def bar(frac, width=34):
    n = int(round(frac * width))
    return GREEN(FULL * n) + DIM(EMPTY * (width - n))


# ------------------------------------------------------------------ steps
def check_inputs():
    if ' ' in ROOT:
        fail('The project folder path contains spaces.',
             f'Now: {ROOT}', 'Move it to a path without spaces, e.g. C:\\custom_fw (make breaks on spaces).')
    if not os.path.isfile(os.path.join(JL, 'pi32', 'bin', 'clang.exe')) or not os.path.isfile(MAKE):
        fail('Compiler not found (toolchain\\JL or toolchain\\make is missing).',
             'Get a complete copy of the project folder.')
    ok('compiler      toolchain\\JL')
    if not os.path.isfile(BACKUP):
        fail('input\\backup.bin is missing.',
             "The build needs a full flash dump of YOUR board's original factory firmware:",
             '  1. Put the module in UBOOT mode and run fw_tool.bat',
             '  2. Choose "4. Back up the module\'s flash" (saved as flasher\\backups\\backup_<date>_<time>.bin)',
             '  3. Copy that file into input\\, rename it to backup.bin and build again',
             'Do this BEFORE flashing any custom firmware, so the dump is the factory one.')
    ok(f'backup.bin    {os.path.getsize(BACKUP) // 1024} KB')
    if not os.path.isdir(TONES):
        fail('input\\tones\\ is missing - it holds the .msbc tones.')
    tones = sorted(f[:-5] for f in os.listdir(TONES) if f.lower().endswith('.msbc'))
    ok(f'tones         {len(tones)}: {", ".join(tones) if tones else "(none - all factory tones are removed)"}')
    # the JieLi packer inside the SDK build flashes any chip it finds in UBOOT mode
    try:
        sys.path.insert(0, os.path.join(ROOT, 'flasher', 'uboot_tool'))
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            from jldevfind import find_jl_devices
        devs = find_jl_devices()
    except Exception:
        devs = None
    if devs:
        fail('A JieLi chip in UBOOT mode is connected to this PC.',
             'The JieLi packer inside the build would try to flash it.',
             'Unplug the module (or take it out of UBOOT mode), then build again.')
    if devs is None:
        note('(could not check for a connected module - make sure it is unplugged)')
    else:
        ok('no module in UBOOT mode connected')


def compile_sdk():
    env = os.environ.copy()
    env['JL_DIR'] = JL
    # JieLi's post-build script runs tools (remove_tailing_zeros ...) from sdk\cpu\br25\tools by bare name;
    # put that folder on PATH and allow cmd to run programs from the current folder
    env.pop('NoDefaultCurrentDirectoryInExePath', None)
    env['PATH'] = os.pathsep.join([os.path.join(SDK, 'tools', 'utils'), os.path.dirname(MAKE), TOOLS, env.get('PATH', '')])
    jl_root = 'JL_ROOT=' + JL.replace('\\', '/')
    mk = open(os.path.join(SDK, 'Makefile'), encoding='utf-8', errors='ignore').read()
    n_src = len(re.findall(r'\.c \\\s*$', mk, re.M)) or 475

    subprocess.run([MAKE, jl_root, 'clean'], cwd=SDK, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log = open(LOG, 'w', encoding='utf-8', errors='replace')
    p = subprocess.Popen([MAKE, jl_root, '-j8'], cwd=SDK, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', bufsize=1)
    q = queue.Queue()
    def reader():
        for l in p.stdout:
            q.put(l)
        q.put(None)                                 # end of output
    threading.Thread(target=reader, daemon=True).start()

    done, frac, label, i, t0 = 0, 0.0, 'starting', 0, time.time()
    last_pct, eof = -1, False
    try:
        while not eof:
            while not q.empty():
                line = q.get()
                if line is None:
                    eof = True
                    break
                log.write(line)
                s = line.strip()
                if s.startswith('+CC '):
                    done += 1
                    frac = 0.80 * min(done, n_src) / n_src
                    label = os.path.basename(s[4:])
                elif s.startswith('+AS '):
                    frac, label = 0.82, 'assembling'
                elif s.startswith('+LINK'):
                    frac, label = 0.85, 'linking + optimising (LTO)'
                elif s.startswith('+POST-BUILD'):
                    frac, label = 0.94, 'JieLi packer'
            if eof:
                break
            if TTY:
                lab = (label[:26] + '..') if len(label) > 28 else label
                sys.stdout.write(f'\r      {CYAN(SPIN[i % len(SPIN)])} {bar(frac)} {int(frac * 100):3d}%  {DIM(lab.ljust(28))}   ')
                sys.stdout.flush()
            elif int(frac * 4) != last_pct:
                last_pct = int(frac * 4)
                print(f'      {int(frac * 100):3d}%  {label}')
            i += 1
            time.sleep(0.08)
    except KeyboardInterrupt:
        p.kill()
        log.close()
        print()
        fail('Build cancelled.')
    p.wait()
    log.close()
    secs = time.time() - t0
    if TTY:
        sys.stdout.write(f'\r      {GREEN(TICK)} {bar(1.0 if p.returncode == 0 else frac)} '
                         f'{"100" if p.returncode == 0 else int(frac * 100)}%  {DIM(f"{done} files, {secs:.0f} s")}{" " * 20}\n')
    missing = sorted({l.split("'")[1] for l in open(LOG, encoding='utf-8', errors='replace') if 'is not recognized as' in l})
    if missing:
        fail('A build tool could not be run: ' + ', '.join(missing), 'Full output: build.log')
    if p.returncode != 0:
        errs = [l.rstrip() for l in open(LOG, encoding='utf-8', errors='replace') if 'error' in l.lower()][:12]
        fail('The SDK build failed.', *(RED(e) for e in errs), 'Full output: build.log')
    else:
        ok(f'compiled {done} source files in {secs:.0f} s')


def check_build():
    log = open(LOG, encoding='utf-8', errors='replace').read()
    if not (os.path.isfile(ISD) and os.path.isfile(APP)) or os.path.getmtime(ISD) < os.path.getmtime(APP) or 'ERROR' in log:
        fail('The JieLi packer reported an error, or its output is stale.',
             'Usually a module in UBOOT mode was connected during the build.',
             'Unplug the module (or take it out of UBOOT mode), then build again. Details: build.log')
    ok(f'program       {os.path.getsize(APP):,} bytes')


def pack():
    if os.path.isfile(OUT):
        os.remove(OUT)                             # never leave an old image that looks new
    os.makedirs(RELEASE, exist_ok=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'make_custom_fw.py'), ISD, BACKUP, BACKUP, OUT, TONES],
                       cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    out = r.stdout + r.stderr
    if r.returncode != 0 or not os.path.isfile(OUT):
        msg = [l for l in out.strip().splitlines() if l.strip()][-4:]
        fail('Packing failed.', *(RED(m) for m in msg))
    m = re.search(r'original: key (0x[0-9a-f]+)', out)
    if m:
        ok(f'chip key      {m.group(1)} (read from backup.bin)')
    tones = re.findall(r'tone \S+\s+-> (\S+) \(\d+ -> (\d+) bytes\)', out)
    dropped = re.findall(r'tone (\S+)\s+dropped', out)
    if tones:
        ok(f'tones         {len(tones)} swapped in, {sum(int(b) for _, b in tones) / 1024:.1f} KB'
           + (f', {len(dropped)} removed' if dropped else ''))
    lay = re.search(r'VM (0x[0-9a-f]+) size (0x[0-9a-f]+)', out.split('app.bin')[-1])
    vm_min = re.search(r'VM 0x[0-9a-f]+ size (0x[0-9a-f]+)', out)
    free = int(lay.group(2), 16) - int(vm_min.group(1), 16) if lay and vm_min else None
    ok('verified      headers, checksums and encryption')
    return free


def summary(free, secs):
    w = 50
    h, v, tl, tr, bl, br = ('─', '│', '┌', '┐', '└', '┘') if UNI else ('-', '|', '+', '+', '+', '+')
    rows = [('Firmware', 'release\\fw.bin'),
            ('Size', f'{os.path.getsize(OUT) // 1024} KB image'),
            ('Flash free', f'{free:,} bytes' if free is not None else '?'),
            ('Time', f'{secs:.0f} s')]
    title = ' BUILD OK '
    print()
    print('   ' + GREEN(tl + h * 3 + BOLD(title) + h * (w - 3 - len(title)) + tr))
    for k, val in rows:
        print('   ' + GREEN(v) + f'  {k:<11} {val}'.ljust(w) + GREEN(v))
    print('   ' + GREEN(bl + h * w + br))
    print(DIM('   Next: run fw_tool.bat and choose 1. Flash my firmware'))


def main():
    banner()
    t0 = time.time()
    try:
        step(1, 4, 'Checking inputs')
        check_inputs()
        print()
        step(2, 4, 'Compiling the firmware')
        compile_sdk()
        print()
        step(3, 4, 'Checking the build')
        check_build()
        print()
        step(4, 4, 'Packing release\\fw.bin')
        free = pack()
    except Fail:
        print(f'\n   {RED(BOLD("BUILD FAILED"))}')
        return 1
    summary(free, time.time() - t0)
    return 0


if __name__ == '__main__':
    sys.exit(main())
