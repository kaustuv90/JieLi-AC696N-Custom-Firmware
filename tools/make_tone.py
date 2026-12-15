"""Make a firmware tone (.msbc) from any audio file (wav, mp3, m4a, ogg, flac ...).

usage:  python tools\\make_tone.py <tone name> <audio file> [--gain dB] [--no-normalize] [--preview out.wav]

  tone name   a tone of the firmware: bt_conn, bt_dconn, low_power, power_on, ring
  --gain      extra gain in dB after normalising (default 0; e.g. -3 = quieter)
  --no-normalize  keep the file's own loudness instead of normalising to full scale
  --preview   also write a WAV of exactly what the module will play
  --trim-db   silence threshold for cutting start/end, dB below the peak (default -50;
              use e.g. -35 if a noisy tail is left on)

Writes input\\tones\\<name>.msbc (16 kHz mono mSBC, 57-byte frames + 1 pad byte).
The next build_fw.bat picks it up. Uses tools\\ffmpeg\\ffmpeg.exe.
"""
import argparse, array, math, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FF = os.path.join(ROOT, 'tools', 'ffmpeg', 'ffmpeg.exe')
OUT_DIR = os.path.join(ROOT, 'input', 'tones')
TONES = ('bt_conn', 'bt_dconn', 'low_power', 'power_on', 'ring')   # tone directory of backup.bin
RATE = 16000

ap = argparse.ArgumentParser(description='Convert an audio file into a firmware tone (.msbc)')
ap.add_argument('name', help='tone name, e.g. power_on')
ap.add_argument('audio', help='input audio file')
ap.add_argument('--gain', type=float, default=0.0, help='extra gain in dB (default 0)')
ap.add_argument('--no-normalize', action='store_true', help='do not normalise loudness')
ap.add_argument('--preview', metavar='WAV', help='also write a preview WAV here')
ap.add_argument('--trim-db', type=float, default=-50.0, help='silence threshold in dB below peak (default -50)')
args = ap.parse_args()

name = os.path.splitext(os.path.basename(args.name))[0]
if name not in TONES:
    sys.exit(f'unknown tone "{name}". Tones in the firmware: {", ".join(TONES)}')
if not os.path.isfile(args.audio):
    sys.exit(f'audio file not found: {args.audio}')
if not os.path.isfile(FF):
    sys.exit(f'ffmpeg missing: {FF}')

# 1. decode to 16 kHz mono 16-bit PCM
r = subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-i', args.audio,
                    '-ac', '1', '-ar', str(RATE), '-f', 's16le', '-'], capture_output=True)
if r.returncode:
    sys.exit('ffmpeg could not read the file:\n' + r.stderr.decode(errors='ignore')[-400:])
a = array.array('h', r.stdout)
if not a or max(abs(x) for x in a) == 0:
    sys.exit('the audio is empty or silent')

# 2. cut silence at the start and the end (below --trim-db of the peak), short fade-out
pk = max(abs(x) for x in a)
thr = pk * 10 ** (-abs(args.trim_db) / 20)
start = 0
while start < len(a) and abs(a[start]) < thr:
    start += 1
end = len(a)
while end > start and abs(a[end - 1]) < thr:
    end -= 1
a = a[max(0, start - 80):min(len(a), end + 480)]
fade = min(480, len(a))                                  # 30 ms fade-out, no click at the end
for i in range(fade):
    a[len(a) - 1 - i] = int(a[len(a) - 1 - i] * i / fade)
a.extend([0] * 1200)                                     # 75 ms silence so the last frame is flushed

# 3. loudness: normalise to full scale (+3 dB into a limiter at -1 dB) unless told not to
g = (0.0 if args.no_normalize else 20 * math.log10(32767 / pk) + 3) + args.gain
af = f'volume={g:.2f}dB,alimiter=limit=0.89:attack=5:release=80:level=disabled'

# 4. encode mSBC
r = subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-f', 's16le', '-ar', str(RATE), '-ac', '1',
                    '-i', '-', '-af', af, '-c:a', 'sbc', '-msbc', '1', '-f', 'sbc', '-'],
                   input=a.tobytes(), capture_output=True)
if r.returncode:
    sys.exit('mSBC encode failed:\n' + r.stderr.decode(errors='ignore')[-400:])
raw = r.stdout
frames = [raw[i:i + 57] for i in range(0, len(raw), 57)]
assert len(raw) % 57 == 0 and all(f[0] == 0xAD for f in frames), 'unexpected encoder output'
data = b''.join(f + b'\x00' for f in frames)            # firmware layout: 57-byte frame + 1 pad byte

os.makedirs(OUT_DIR, exist_ok=True)
out = os.path.join(OUT_DIR, name + '.msbc')
open(out, 'wb').write(data)

# 5. optional preview = decode of exactly what goes into the firmware
if args.preview:
    p = subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'sbc', '-i', '-',
                        '-c:a', 'pcm_s16le', args.preview], input=raw, capture_output=True)

print(f'{name}.msbc: {len(frames)} frames, {len(frames) * 0.0075:.2f} s, {len(data)} bytes')
print('  ->', out)
if args.preview:
    print('  preview:', args.preview if p.returncode == 0 else 'failed')
total = sum(os.path.getsize(os.path.join(OUT_DIR, f)) for f in os.listdir(OUT_DIR) if f.endswith('.msbc'))
print(f'all .msbc tones now {total} bytes (build checks they still fit)')
