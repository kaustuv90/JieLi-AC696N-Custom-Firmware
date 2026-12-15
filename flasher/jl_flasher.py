"""
JieLi flash tool - an easy menu around the JieLi UBOOT tool (flasher\\uboot_tool).

The USB/SCSI protocol, the chip loader and the device search are the original
jl-uboot-tool code; this file only adds the menu, checks, backups and verify.
"""
import os, sys, time, struct, datetime, subprocess, traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                          # custom_fw
UBOOT = HERE / 'uboot_tool'
sys.path.insert(0, str(UBOOT))

def _need_packages():
    missing = []
    for mod, pkg in (('yaml', 'pyyaml'), ('tqdm', 'tqdm'), ('crcmod', 'crcmod')):
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if not missing:
        return
    print('\n  The flash tool needs these Python packages: ' + ' '.join(missing))
    try:
        yes = input('  Install them now? [Y/n]: ').strip().lower() in ('', 'y', 'yes')
    except EOFError:
        yes = False
    if yes and subprocess.call([sys.executable, '-m', 'pip', 'install', *missing]) == 0:
        print('  Installed.\n')
        return
    print('\n  Install them in a command window, then start the tool again:')
    print('    python -m pip install ' + ' '.join(missing))
    input('\n  Press Enter to close...')
    sys.exit(1)


_need_packages()

import yaml
from tqdm import tqdm
from scsiio import SCSIDev
from scsiio.common import SCSIException
from jltech.uboot import JL_UBOOT, JL_LoaderV2
from jltech.cipher import cipher_bytes, jl_crc_cipher
from jltech.crc import jl_crc16
from jltech.utils import hexdump
from jldevfind import find_jl_devices
import ui
from ui import CYAN, GREEN, RED, YEL, DIM, BOLD

FIRMWARE  = ROOT / 'release' / 'fw.bin'
ORIGINAL  = ROOT / 'input' / 'backup.bin'
BACKUPS   = HERE / 'backups'
LOGFILE   = HERE / 'flash_log.txt'
KEEP_AUTO_BACKUPS = 5       # newest before_flash_*.bin files kept; your own backup_*.bin are never deleted
SECTOR    = 0x1000

DATA = UBOOT / 'data'
JL_CHIPS   = yaml.safe_load(open(DATA / 'chips.yaml'))
JL_LOADERS = yaml.safe_load(open(DATA / 'usb-loaders.yaml'))

DEV_TYPES = {0x00: 'none', 0x01: 'SDRAM', 0x02: 'SD card', 0x03: 'SPI NOR flash on SPI0',
             0x04: 'SPI NAND flash on SPI0', 0x05: 'OTP', 0x16: 'SPI NOR flash on SPI1',
             0x17: 'SPI NAND flash on SPI1'}

FLASH_MAKERS = {0x85: 'Puya', 0xEF: 'Winbond', 0xC8: 'GigaDevice', 0x5E: 'Zbit', 0x0B: 'XTX',
                0x20: 'XMC', 0x68: 'Boya', 0x1C: 'EON', 0xC2: 'Macronix', 0x9D: 'ISSI', 0xA1: 'Fudan'}


def log(msg):
    with open(LOGFILE, 'a', encoding='utf-8') as f:
        f.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n')


def ask(prompt, default=None):
    try:
        s = input(prompt).strip()
    except EOFError:
        raise KeyboardInterrupt
    return s if s else (default if default is not None else '')


def ask_yes(prompt):
    return ask(prompt + ' [y/N]: ').lower() in ('y', 'yes')


def ask_int(prompt, default=None):
    while True:
        s = ask(prompt + (f' [{default}]' if default is not None else '') + ': ',
                str(default) if default is not None else '')
        try:
            return int(s, 0)
        except ValueError:
            print('  Please enter a number (e.g. 4096 or 0x1000).')


def volume_set():
    """Which \\\\.\\HarddiskVolumeN exist right now (cheap, sends nothing to any device)."""
    if os.name != 'nt':
        return frozenset()
    return frozenset(i for i in range(4096) if os.path.exists('\\\\.\\HardDiskVolume%d' % i))


def menu_key(prompt):
    """Wait for one menu key. Returns the key, '' for Enter, or None when a USB drive was
    plugged in or removed (the menu then redraws and updates the module status)."""
    if os.name != 'nt' or not sys.stdin.isatty():
        return ask(prompt)
    import msvcrt
    print(prompt, end='', flush=True)
    vols, last = volume_set(), time.time()
    while True:
        while msvcrt.kbhit():
            ch = msvcrt.getwch()
            if ch == '\x03':
                raise KeyboardInterrupt
            if ch in ('\x00', '\xe0'):           # arrow/function keys: skip the 2nd code
                msvcrt.getwch(); continue
            if ch in '\r\n':
                print(); return ''
            if ch.isdigit():
                print(ch); return ch
        if time.time() - last >= 1:
            last = time.time()
            if volume_set() != vols:
                time.sleep(0.5)                    # let Windows finish mounting/removing it
                return None
        time.sleep(0.05)


def pause():
    ask('\n  ' + DIM('Press Enter to continue...'))


def human(n):
    return f'{n} bytes' if n < 1024 else f'{n/1024:.1f} KB'


# ---------------------------------------------------------------------------
#  Firmware image checks (offline, no chip needed)
# ---------------------------------------------------------------------------

def _crc16(d, c=0):
    return jl_crc16(bytes(d), c)


def _keystream_xor(buf, start, end, key, base):
    for a in range(start, end, 32):
        k = (key ^ ((a - base) >> 2)) & 0xffff
        for i in range(min(32, end - a)):
            buf[a + i] ^= k & 0xff
            k = ((k << 1) ^ (0x1021 if k & 0x8000 else 0)) & 0xffff


def check_image(data, chip_key=None, flash_size=None):
    """Return (ok, [messages]). ok=False means: do not flash."""
    msgs, ok = [], True
    if len(data) < 0x2000:
        return False, ['File is too small to be a firmware image.']
    if flash_size and len(data) > flash_size:
        return False, [f'File is {human(len(data))} but the chip flash is only {human(flash_size)}.']
    if len(data) % SECTOR:
        msgs.append('Note: size is not a multiple of 4 KB.')

    h = bytearray(data[:32])
    _keystream_xor(h, 0, 32, 0xFFFF, 0)
    if struct.unpack_from('<H', h, 0)[0] != _crc16(h[2:32]):
        return False, ['Boot header at 0x0 is not valid - this is not a JieLi flash image.']
    pid = bytes(data[16:32]).rstrip(b'\xff\x00').decode('ascii', 'replace')
    fsz = struct.unpack_from('<I', h, 8)[0]
    msgs.append(f'Boot header OK  (product "{pid}", flash size field 0x{fsz:X})')

    if chip_key is not None:
        a = bytearray(data[0x1000:0x1020])
        _keystream_xor(a, 0, 32, chip_key, 0)
        if struct.unpack_from('<H', a, 0)[0] == _crc16(a[2:32]):
            msgs.append(f'App header decrypts with the chip key 0x{chip_key:04X}  -> image matches this chip')
        else:
            ok = False
            msgs.append(f'App header does NOT decrypt with the chip key 0x{chip_key:04X}.')
            msgs.append('The module would not boot this image (made for a different chip key).')
    return ok, msgs


_backup_key = {}


def key_of_image(data):
    """Find the chip key an image was encrypted with (the one that makes its app header CRC valid)."""
    hdr = bytes(data[0x1000:0x1020])
    if len(hdr) < 32:
        return None
    for k in range(0x10000):
        a = bytearray(hdr)
        _keystream_xor(a, 0, 32, k, 0)
        if struct.unpack_from('<H', a, 0)[0] == _crc16(a[2:32]):
            return k
    return None


def expected_key(chip):
    """Chip key to check images against: the connected module's, else the one input\\backup.bin uses."""
    if chip.connected and chip.key is not None:
        return chip.key, 'connected module'
    if ORIGINAL.is_file():
        st = ORIGINAL.stat()
        sig = (st.st_size, st.st_mtime)
        if _backup_key.get('sig') != sig:
            _backup_key.update(sig=sig, key=key_of_image(ORIGINAL.read_bytes()))
        if _backup_key['key'] is not None:
            return _backup_key['key'], 'from input\\backup.bin'
    return None, ''


def show_checks(ok, msgs):
    for m in msgs:
        bad = 'NOT' in m or 'not ' in m or m.startswith('File is') or 'would not boot' in m
        (ui.err if bad else (ui.info if m.startswith('Note') else ui.ok))(m)


# ---------------------------------------------------------------------------
#  Chip connection (protocol code = original jl-uboot-tool)
# ---------------------------------------------------------------------------

class Chip:
    def __init__(self):
        self.dev = None
        self.ldr = None

    @property
    def connected(self):
        return self.ldr is not None

    def close(self):
        try:
            if self.dev: self.dev.close()
        except Exception:
            pass
        self.dev = self.ldr = None

    def _inquiry(self, dev):
        d = bytearray(36)
        dev.execute(b'\x12\x00\x00' + len(d).to_bytes(2, 'big') + b'\x00', None, d)
        return (str(d[8:16], 'ascii').strip(), str(d[16:32], 'ascii').strip(), str(d[32:36], 'ascii').strip())

    def alive(self):
        """True if the open connection still answers; drops a stale one (module unplugged/replugged)."""
        if not self.connected:
            return False
        try:
            self.ldr.chip_key()
            return True
        except Exception:
            log('stale connection dropped')
            self.close()
            return False

    def connect(self):
        if self.alive():
            return True
        print('\n  ' + BOLD('Looking for the module in UBOOT mode...') + DIM('  (Ctrl+C to cancel)'))
        ui.info('Plug the module into the PC by USB - it switches to UBOOT mode by itself.')
        ui.info('(If it does not: use your old method to enter download mode.)')
        t0, devs = time.time(), []
        try:
            while not devs:
                devs = find_jl_devices()
                if not devs:
                    sp = '|/-\\'[int(time.time()-t0) % 4]
                    print(f'\r  {CYAN(sp)} waiting {int(time.time()-t0):3d} s ', end='', flush=True)
                    time.sleep(1)
        except KeyboardInterrupt:
            print('\n  Cancelled.')
            return False
        print()
        if len(devs) > 1:
            for i, d in enumerate(devs):
                print(f'  {i}: {d["name"]}')
            n = ask_int('Which device', 0)
            path = devs[n]['path']
        else:
            path = devs[0]['path']
        ui.ok(f'Found: {devs[0]["name"] if len(devs) == 1 else path}')

        dev = SCSIDev(path)
        vendor, product, rev = self._inquiry(dev)
        chip = vendor.lower()
        if chip not in JL_CHIPS:
            dev.close()
            print(f'  "{vendor}" is not a known JieLi chip.')
            return False
        spec = JL_CHIPS[chip]

        if product == 'UBOOT1.00':
            if chip not in JL_LOADERS:
                dev.close(); print(f'  No loader available for {chip}.'); return False
            ls = JL_LOADERS[chip]
            boot = JL_UBOOT(dev)
            mengli = False
            if 'uboot1.00' in spec and 'quirks' in spec['uboot1.00']:
                mengli = spec['uboot1.00']['quirks'].get('memory-rw-mengli-crypt') == True
            cipher = ls.get('encryption', 'none')
            mengli = (not mengli and cipher == 'MengLi') or (mengli and cipher != 'MengLi')
            addr = ls['address']
            with open(DATA / ls['file'], 'rb') as f:
                while True:
                    blk = f.read(ls.get('blocksize', 512))
                    if not blk: break
                    if cipher == 'RxGp':
                        boot.mem_write_rxgp(addr, blk)
                    else:
                        boot.mem_write(addr, cipher_bytes(jl_crc_cipher, blk) if mengli else blk)
                    addr += len(blk)
            try:
                boot.mem_jump(ls['address'], 0x0001)    # target 1 = SPI NOR, default clock/mode
            except SCSIException:
                dev.close(); print('  !! Failed to start the loader.'); return False
            print('  Loader started.')

        self.dev, self.ldr = dev, JL_LoaderV2(dev)
        self.chip, self.series = chip.upper(), '/'.join(spec['name'])
        try:
            self.io_max = self.ldr.usb_buffer_size() or 512
        except Exception:
            self.io_max = 512
        self.io_max = min(self.io_max, 0x10000 - 1)
        try:
            self.key = self.ldr.chip_key()
        except Exception:
            self.key = None
        try:
            od = self.ldr.online_device()
            self.dev_type, self.flash_id = od['type'], od['id']
        except Exception:
            self.dev_type, self.flash_id = None, None
        cap = (self.flash_id or 0) & 0xFF
        self.flash_size = (1 << cap) if 16 <= cap <= 27 else None
        log(f'connected {self.chip} key={self.key} id={self.flash_id}')
        self.print_info()
        return True

    def print_info(self):
        print('\n' + ui.box_top('Module'))
        print(ui.box_row(f'Chip        {BOLD(str(self.chip))} ({self.series} series)'))
        print(ui.box_row('Chip key    ' + (BOLD(f'0x{self.key:04X}') if self.key is not None else 'unknown')))
        if self.flash_id is not None:
            mk = FLASH_MAKERS.get((self.flash_id >> 16) & 0xFF, 'unknown maker')
            print(ui.box_row(f'Flash       ID 0x{self.flash_id:06X} ({mk})'))
            print(ui.box_row(f'            {DEV_TYPES.get(self.dev_type, hex(self.dev_type or 0))}'))
        print(ui.box_row('Flash size  ' + (human(self.flash_size) if self.flash_size else 'unknown')))
        print(ui.box_bot())

    # ---- flash primitives with progress ----
    def read(self, addr, length, desc='Reading'):
        out = bytearray()
        with tqdm(total=length, **ui.bar_args(desc)) as t:
            while len(out) < length:
                n = min(self.io_max, length - len(out))
                out += self.ldr.flash_read(addr + len(out), n)
                t.update(n)
        return bytes(out)

    def write(self, addr, data):
        p = 0
        while p < len(data):
            n = min(self.io_max, len(data) - p)
            self.ldr.flash_write(addr + p, data[p:p+n])
            p += n

    def erase_range(self, addr, length, desc='Erasing'):
        s, e = addr & ~0xFFF, (addr + length + 0xFFF) & ~0xFFF
        a = s
        with tqdm(total=e - s, **ui.bar_args(desc)) as t:
            while a < e:
                if (a & 0xFFFF) == 0 and e - a >= 0x10000:
                    self.ldr.flash_erase_block(a); step = 0x10000
                else:
                    self.ldr.flash_erase_sector(a); step = 0x1000
                a += step; t.update(step)


# ---------------------------------------------------------------------------
#  High level operations
# ---------------------------------------------------------------------------

def backup_flash(chip, tag='backup'):
    size = chip.flash_size or ask_int('Flash size is unknown. How many bytes to read', 0x40000)
    data = chip.read(0, size, 'Backing up')
    BACKUPS.mkdir(exist_ok=True)
    fn = BACKUPS / f'{tag}_{datetime.datetime.now():%Y%m%d_%H%M%S}.bin'
    fn.write_bytes(data)
    ui.ok(f'Saved {human(len(data))} -> {fn.relative_to(ROOT)}')
    log(f'backup {fn.name} {len(data)}')
    if tag == 'before_flash':
        prune_auto_backups(fn, data)
    return data, fn


def prune_auto_backups(newest, data):
    """Tidy flasher\\backups: only automatic before_flash_*.bin copies are touched.
    Copies identical to the new one are removed, then only the newest KEEP_AUTO_BACKUPS stay.
    Backups made with option 4 (backup_*.bin) and any other file are never deleted."""
    autos = sorted(BACKUPS.glob('before_flash_*.bin'), key=lambda p: p.stat().st_mtime, reverse=True)
    gone = []
    for p in autos:
        if p == newest:
            continue
        try:
            if p.stat().st_size == len(data) and p.read_bytes() == data:
                p.unlink(); gone.append(p.name)
        except OSError:
            pass
    autos = [p for p in autos if p.exists()]
    for p in autos[KEEP_AUTO_BACKUPS:]:
        try:
            p.unlink(); gone.append(p.name)
        except OSError:
            pass
    if gone:
        ui.info(f'Tidied backups: removed {len(gone)} older automatic copies '
                f'(keeping the newest {KEEP_AUTO_BACKUPS}; your own backup_*.bin are never deleted)')
        log('removed old auto backups: ' + ' '.join(gone))


def flash_with_retry(chip, path):
    """Flash; if the USB connection drops, reconnect and run the whole flash once more.
    Safe to repeat: it re-backs up, rewrites only what differs and verifies everything."""
    try:
        return flash_image(chip, path)
    except SCSIException as e:
        log(f'USB error during flash: {e} -> reconnect and retry')
        chip.close()
        print(); ui.warn(f'USB connection dropped ({e}).')
        ui.info('Reconnecting and retrying automatically...')
        if not chip.connect():
            print(); ui.err('Could not reconnect. Plug the module in again and choose Flash again.')
            ui.info('(If the flash was interrupted, the module still enters UBOOT mode - just reflash.)')
            return False
        return flash_image(chip, path, confirm=False)


def flash_image(chip, path, confirm=True):
    path = Path(path)
    if not path.is_file():
        ui.err(f'File not found: {path}'); return
    data = path.read_bytes()
    print('\n  ' + BOLD('File: ') + f'{path}  ' + DIM(f'({human(len(data))})'))
    ok, msgs = check_image(data, chip.key, chip.flash_size)
    show_checks(ok, msgs)
    if confirm:
        if not ok:
            print(); ui.err('STOP: this file is not safe to flash on this module.')
            if not ask_yes('  Flash it anyway? (only if you really know why)'):
                return
        if not ask_yes(f'\n  Write this firmware to the module?'):
            ui.info('Cancelled.'); return

    log(f'flash start {path} {len(data)}')
    t_start = time.time()
    ui.step(1, 3, 'Backing up the current flash')
    old, bfile = backup_flash(chip, 'before_flash')

    # sectors that actually change
    pad = data + b'\xff' * (-len(data) % SECTOR)
    changed = [a for a in range(0, len(pad), SECTOR) if pad[a:a+SECTOR] != old[a:a+SECTOR]]
    ui.step(2, 3, f'Writing {len(changed)} of {len(pad)//SECTOR} sectors that differ')
    if not changed:
        ui.ok('nothing to write - the module already has this firmware')
    if changed:
        with tqdm(total=len(changed)*SECTOR, **ui.bar_args('Writing')) as t:
            for a in changed:
                chip.ldr.flash_erase_sector(a)
                blk = pad[a:a+SECTOR]
                if blk != b'\xff' * SECTOR:
                    chip.write(a, blk)
                t.update(SECTOR)

    ui.step(3, 3, 'Verifying every byte')
    for attempt in (1, 2):
        back = chip.read(0, len(pad), 'Verifying')
        bad = [a for a in range(0, len(pad), SECTOR) if back[a:a+SECTOR] != pad[a:a+SECTOR]]
        if not bad:
            ui.result_box(True, [f'{BOLD(path.name)} written and verified',
                                 f'{len(changed)} sectors written in {time.time() - t_start:.0f} s',
                                 '',
                                 YEL('Unplug the USB cable to run the new firmware.'),
                                 DIM('(While connected to the PC it goes back to UBOOT.)')])
            log(f'flash OK {path.name}')
            return True
        if attempt == 1:
            ui.warn(f'{len(bad)} sector(s) did not match - rewriting them once more...')
            for a in bad:
                chip.ldr.flash_erase_sector(a)
                if pad[a:a+SECTOR] != b'\xff' * SECTOR:
                    chip.write(a, pad[a:a+SECTOR])
    ui.result_box(False, [RED('VERIFY FAILED at ' + ', '.join(hex(a) for a in bad[:4])),
                          'Do NOT unplug. Try flashing again, or restore your',
                          'backup with option 2, file in flasher\\backups\\:',
                          f'  {bfile.name}'])
    log(f'flash VERIFY FAILED {path.name} bad={bad[:8]}')
    return False


def verify_against(chip, path):
    data = Path(path).read_bytes()
    back = chip.read(0, len(data), 'Reading')
    bad = [a for a in range(0, len(data), SECTOR) if back[a:a+SECTOR] != data[a:a+SECTOR]]
    if not bad:
        print(); ui.ok(f'Module flash is IDENTICAL to {Path(path).name}')
    else:
        print(); ui.warn(f'Module differs from {Path(path).name} in {len(bad)} sector(s): '
              + ', '.join(hex(a) for a in bad[:12]) + (' ...' if len(bad) > 12 else ''))
        if all(a >= 0x3A000 for a in bad):
            ui.info('(Only the settings/pairing area differs - this is normal after the module has run.)')


def pick_bin(default):
    files = []
    for d in (ROOT / 'release', ROOT / 'input', BACKUPS):
        if d.is_dir():
            files += sorted(d.glob('*.bin'), key=lambda p: p.stat().st_mtime, reverse=True)
    print('\n  ' + BOLD('Firmware files:'))
    for i, f in enumerate(files):
        print(f'   {CYAN(f"{i+1:2d}")}  {f.relative_to(ROOT)}  ' + DIM(f'({human(f.stat().st_size)}, '
              f'{datetime.datetime.fromtimestamp(f.stat().st_mtime):%d %b %H:%M})'))
    print(f'   {CYAN(" 0")}  type a path')
    n = ask_int('  Choose', files.index(default) + 1 if default in files else 1)
    if n == 0:
        return Path(ask('  Path: ').strip('"'))
    return files[n-1] if 1 <= n <= len(files) else None


# ---------------------------------------------------------------------------
#  Advanced (all original jl-uboot-tool commands)
# ---------------------------------------------------------------------------

def advanced(chip):
    while True:
        print('''
  ------------- Advanced (all JieLi UBOOT tool features) -------------
   1. Read flash region to file        (read)
   2. Write file to flash address      (write)
   3. Erase flash region               (erase)
   4. Erase WHOLE chip                 (erasechip)
   5. Hex dump flash                   (dump)
   6. Read RAM to file                 (memread)
   7. Write file to RAM                (memwrite)
   8. Hex dump RAM                     (memdump)
   9. Jump to RAM address              (memjump)
  10. Reset with code                  (reset <arg>)
  11. Burn chip key  (PERMANENT!)      (burnchipkey)
  12. Flash CRC16 of a region
  13. Loader version / mask-ROM ID
  14. List JieLi USB devices           (jldevfind)
  15. Run code in RAM                  (jlrunner)
  16. Open the original UBOOT shell    (jluboottool, type commands)
   0. Back
  ----------------------------------------------------------------------''')
        c = ask('  Choose: ')
        try:
            if c == '0':
                return
            if c in ('14', '15', '16'):
                chip.close()
                tool = {'14': 'jldevfind.py', '15': 'jlrunner.py', '16': 'jluboottool.py'}[c]
                extra = []
                if c == '15':
                    extra = [ask('  Load address (e.g. 0x12000): '), ask('  Code file: ').strip('"')]
                    a = ask('  Argument (Enter for 0): ')
                    if a: extra = ['--arg', a] + extra
                print(f'  Starting {tool} ... (type "exit" to come back)' if c == '16' else '')
                subprocess.call([sys.executable, str(UBOOT / tool)] + extra, cwd=str(UBOOT))
                continue
            if not chip.connect():
                continue
            L = chip.ldr
            if c == '1':
                a = ask_int('  Address', 0); n = ask_int('  Length', chip.flash_size or 0x40000)
                fn = ask('  Save as', str(BACKUPS / f'read_{a:06x}_{n:x}.bin')).strip('"')
                Path(fn).write_bytes(chip.read(a, n)); print(f'  Saved {fn}')
            elif c == '2':
                fn = Path(ask('  File: ').strip('"')); a = ask_int('  Address', 0)
                d = fn.read_bytes()
                print(f'  {human(len(d))} -> 0x{a:X}..0x{a+len(d):X} (4 KB sectors around it are erased first)')
                if ask_yes('  Write?'):
                    log(f'adv write {fn} @{a:#x}')
                    chip.erase_range(a, len(d)); chip.write(a, d)
                    print('  Verify: ' + ('OK' if chip.read(a, len(d), 'Verifying') == d else 'MISMATCH!'))
            elif c == '3':
                a = ask_int('  Address', 0); n = ask_int('  Length', 0x1000)
                if ask_yes(f'  Erase 0x{a & ~0xFFF:X}..0x{(a+n+0xFFF) & ~0xFFF:X}?'):
                    log(f'adv erase {a:#x} {n:#x}'); chip.erase_range(a, n); print('  Erased.')
            elif c == '4':
                print('  This erases EVERYTHING. The module will not work until you flash it again.')
                if ask('  Type ERASE to confirm: ') == 'ERASE':
                    log('adv erasechip')
                    try:
                        L.flash_erase_chip(); print('  Chip erase command sent (can take a while).')
                    except SCSIException:
                        print('  Chip erase command not supported/timeout - using sector erase instead.')
                        chip.erase_range(0, chip.flash_size or 0x40000)
            elif c == '5':
                a = ask_int('  Address', 0); n = ask_int('  Length', 256)
                hexdump(chip.read(a, n, 'Reading'), base=a)
            elif c in ('6', '8'):
                a = ask_int('  RAM address'); n = ask_int('  Length', 256)
                d = bytearray()
                while len(d) < n:
                    k = min(256, n - len(d)); d += L.mem_read(a + len(d), k)
                if c == '6':
                    fn = ask('  Save as: ').strip('"'); Path(fn).write_bytes(d); print(f'  Saved {fn}')
                else:
                    hexdump(bytes(d), base=a)
            elif c == '7':
                fn = Path(ask('  File: ').strip('"')); a = ask_int('  RAM address')
                d = fn.read_bytes()
                for p in range(0, len(d), 256):
                    L.mem_write(a + p, d[p:p+256])
                print(f'  Wrote {human(len(d))} to RAM 0x{a:X}')
            elif c == '9':
                a = ask_int('  RAM address'); arg = ask_int('  Argument', 0)
                if ask_yes(f'  Jump to 0x{a:X}?'):
                    try: L.mem_jump(a, arg)
                    except SCSIException as e: print(f'  Code did not return: {e}')
            elif c == '10':
                arg = ask_int('  Reset code', 1)
                try: L.run_app(arg)
                except Exception: pass
                chip.close(); print('  Reset sent. Module disconnected.')
            elif c == '11':
                burn_key(chip)
            elif c == '12':
                a = ask_int('  Address', 0); n = ask_int('  Length (max 0xFFFF)', 0x1000)
                print(f'  CRC16      : 0x{L.flash_crc16(a, n):04X}')
                print(f'  CRC16 raw  : 0x{L.flash_crc16_raw(a, n):04X}')
            elif c == '13':
                for name, fn in (('Loader version', L.version), ('Mask-ROM ID', L.maskrom_id),
                                 ('Read ID', L.read_id), ('Status', L.read_status)):
                    try:
                        v = fn(); print(f'  {name:15s}: ' + (f'0x{v:X}' if isinstance(v, int) else v))
                    except Exception as e:
                        print(f'  {name:15s}: n/a ({e.__class__.__name__})')
        except KeyboardInterrupt:
            print('\n  Cancelled.')
        except SCSIException as e:
            print(f'\n  USB error: {e}\n  The module may have disconnected.'); chip.close()
        except (OSError, ValueError) as e:
            print(f'\n  Error: {e}')


def burn_key(chip):
    print('''
  !!! Chip key is burnt into one-time (eFuse/OTP) memory. It can NEVER be undone.
  !!! A wrong key makes every existing firmware for this module unbootable.
  Your module already has its key and does not need this.''')
    cur = chip.key
    print(f'  Current key: 0x{cur:04X}' if cur is not None else '  Current key: unknown')
    new = ask_int('  New key (hex, e.g. 0x1234)') & 0xFFFF
    if cur is not None:
        if new == cur:
            print('  That key is already burnt. Nothing to do.'); return
        real = new & cur
        if real != new:
            print(f'  Bits can only go 1->0. The result would be 0x{real:04X}, not 0x{new:04X}.')
    if ask('  Type "yes i do" to burn it: ').lower() != 'yes i do':
        print('  Aborted.'); return
    log(f'burnchipkey {new:#06x}')
    r = chip.ldr.write_chipkey(new)
    chip.key = chip.ldr.chip_key()
    print(f'  Result 0x{r:08X}, key is now 0x{chip.key:04X}')


# ---------------------------------------------------------------------------
#  Main menu
# ---------------------------------------------------------------------------

def main():
    os.system('')                          # enable ANSI on Windows consoles
    chip = Chip()
    while True:
        fw = f'{FIRMWARE.relative_to(ROOT)}' + (
            f'  (built {datetime.datetime.fromtimestamp(FIRMWARE.stat().st_mtime):%d %b %H:%M})'
            if FIRMWARE.is_file() else '  (NOT BUILT - run build_fw.bat)')
        found = 0
        if not chip.alive():               # refresh: module may have been unplugged / plugged in since
            try:
                found = len(find_jl_devices())
            except Exception:
                found = 0
            if found == 1:                 # connect by itself so the status shows chip + key
                try:                       # (only loads the JieLi loader into RAM, never writes flash)
                    chip.connect()
                except Exception as e:
                    log(f'auto-connect failed: {e}'); chip.close()
        if chip.connected and chip.key is not None:
            state = GREEN(ui.TICK + f' connected: {chip.chip}, key 0x{chip.key:04X}')
        elif chip.connected:
            state = GREEN(ui.TICK + ' connected')
        elif found > 1:
            state = YEL(f'{found} modules in UBOOT mode') + DIM('  (pick when asked)')
        elif found:
            state = YEL('found, but could not connect') + DIM('  (replug)')
        else:
            state = YEL('- not connected') + DIM('  (plug in by USB)')
        fwline = (GREEN(ui.TICK + ' ') + fw) if FIRMWARE.is_file() else RED(ui.CROSS + ' ' + fw)
        ui.clear()
        ui.banner('JieLi Flash Tool', 'AC696N (BR25)')
        items = [('1', 'Flash my firmware', 'release\\fw.bin'),
                 ('2', 'Flash another file...', ''),
                 ('3', 'Restore ORIGINAL firmware', 'input\\backup.bin'),
                 ('4', "Back up the module's flash", ''),
                 ('5', 'Check module against a file', ''),
                 ('6', 'Module info', ''),
                 ('7', 'Restart module', 'run firmware'),
                 ('8', 'Check a firmware file', 'no module'),
                 ('9', 'Advanced tools', ''),
                 ('0', 'Exit', '')]
        print(ui.box_top('Status'))
        print(ui.box_row('Module    ' + state))
        print(ui.box_row('Firmware  ' + fwline))
        print(ui.box_mid())
        for k, name, note in items:
            print(ui.box_row(f'{CYAN(BOLD(k))}  {name:<29}' + DIM(note)))
        print(ui.box_bot())
        c = menu_key('\n  Choose ' + CYAN('>') + ' ')
        if c is None:                      # module plugged in / removed -> redraw with new status
            continue
        try:
            if c == '0':
                break
            elif c == '8':
                p = pick_bin(FIRMWARE)
                if p and p.is_file():
                    key, src = expected_key(chip)
                    ok, msgs = check_image(p.read_bytes(), key)
                    print(f'\n  {BOLD(p.name)} ' + DIM(f'({human(p.stat().st_size)})') +
                          (DIM(f', checked against chip key 0x{key:04X} ({src}):') if key is not None
                           else DIM(' - chip key unknown (no module, no input\\backup.bin): header only')))
                    show_checks(ok, msgs)
                    print('\n  ' + (GREEN(BOLD('=> looks OK to flash')) if ok else RED(BOLD('=> NOT OK to flash'))))
            elif c == '9':
                advanced(chip)
                continue
            elif c in ('1', '2', '3', '4', '5', '6', '7'):
                if c == '1' and not FIRMWARE.is_file():
                    ui.err('release\\fw.bin does not exist. Run build_fw.bat first.')
                    pause(); continue
                path = None
                if c in ('2', '5'):
                    path = pick_bin(FIRMWARE)
                    if not path: continue
                if not chip.connect():
                    pause(); continue
                if c == '1':
                    flash_with_retry(chip, FIRMWARE)
                elif c == '2':
                    flash_with_retry(chip, path)
                elif c == '3':
                    ui.warn('This puts the factory firmware back (original name, tones and settings).')
                    flash_with_retry(chip, ORIGINAL)
                elif c == '4':
                    backup_flash(chip, 'backup')
                elif c == '5':
                    verify_against(chip, path)
                elif c == '6':
                    chip.print_info()
                elif c == '7':
                    try:
                        chip.ldr.run_app(1)
                    except Exception:
                        pass
                    chip.close()
                    ui.ok('Restart sent.')
                    ui.info('With PC auto-detect, the firmware returns to UBOOT while the USB cable')
                    ui.info('is connected - unplug USB to run it normally.')
            else:
                continue
        except KeyboardInterrupt:
            print(); ui.info('Cancelled.')
        except SCSIException as e:
            print(); ui.err(f'USB error: {e}'); ui.info('The module may have disconnected - try again.')
            log(f'USB error {e}'); chip.close()
        except Exception as e:
            print(); ui.err(f'Unexpected error: {e}')
            log('ERROR ' + traceback.format_exc())
        pause()
    chip.close()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
