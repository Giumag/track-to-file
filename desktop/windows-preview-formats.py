"""Exercise the assembled worker and FFmpeg; synthetic audio only."""
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from audio_export import AUDIO_FORMATS, export_audio

ffmpeg = shutil.which('ffmpeg')
assert ffmpeg, 'Bundled FFmpeg required'
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    source = root / 'synthetic.mp3'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
                    'sine=frequency=440:duration=2', '-metadata', 'title=Fixture', str(source)], check=True)
    digest = hashlib.sha256(source.read_bytes()).digest()
    for fmt in AUDIO_FORMATS:
        target = root / ('converted.' + fmt)
        export_audio(source, target, fmt, ffmpeg)
        assert target.stat().st_size > 0
        assert hashlib.sha256(source.read_bytes()).digest() == digest
        print(f'PASS: bundled {fmt} conversion; source preserved')
