"""Local-only audio export. Originals are never renamed, retagged or replaced."""
from __future__ import annotations

import base64
import hashlib
import os
import shutil
import subprocess
import uuid
from pathlib import Path

MP3_BITRATES = ('auto', '128k', '192k', '256k', '320k')
AUDIO_FORMATS = {
    'mp3': ['-c:a', 'libmp3lame'],
    'wav': ['-c:a', 'pcm_s16le'],
    'flac': ['-c:a', 'flac', '-compression_level', '3', '-sample_fmt', 's16'],
    'm4a': ['-c:a', 'aac', '-b:a', '256k'],
    'opus': ['-c:a', 'libopus', '-b:a', '160k'],
    'ogg': ['-c:a', 'libvorbis', '-q:a', '6'],
    'aiff': ['-c:a', 'pcm_s16be'],
}


def validate_export_bitrate(fmt, bitrate='auto'):
    if not isinstance(bitrate, str) or bitrate not in MP3_BITRATES or (fmt != 'mp3' and bitrate != 'auto'):
        raise ValueError('Invalid MP3 bitrate for output format.')
    return bitrate


def find_ffmpeg() -> str | None:
    found = shutil.which('ffmpeg')
    if found:
        return found
    try:
        from spotdl.utils.ffmpeg import get_ffmpeg_path
        path = get_ffmpeg_path()
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return str(Path(path).resolve())
    except Exception:  # spotDL setup may be incomplete
        pass
    return None


def preserve_tags(source: Path, target: Path, fmt: str, metadata=None) -> None:
    """Copy core ID3 metadata and artwork into native container tags."""
    from mutagen import File
    from mutagen.id3 import ID3, ID3NoHeaderError
    from mutagen.flac import Picture
    from mutagen.mp4 import MP4Cover
    try:
        tags = ID3(source)
    except ID3NoHeaderError:
        if metadata is None:
            return
        tags = ID3()
    if metadata is not None:
        apply_text_tags(tags, metadata)
    audio = File(target)
    if audio is None:
        raise ValueError('Formato esportato non leggibile')
    if audio.tags is None:
        audio.add_tags()
    if fmt == 'mp3':
        tags.save(target)
        return
    if fmt in {'wav', 'aiff'}:
        for frame in tags.values():
            audio.tags.add(frame)
    elif fmt == 'm4a':
        fields = {'TIT2':'\xa9nam', 'TPE1':'\xa9ART', 'TPE2':'aART', 'TALB':'\xa9alb', 'TDRC':'\xa9day', 'TCON':'\xa9gen', 'TCOM':'\xa9wrt'}
        for src, dst in fields.items():
            if tags.get(src):
                audio.tags[dst] = [str(x) for x in tags[src].text]
        for src, dst in [('TRCK', 'trkn'), ('TPOS', 'disk')]:
            if tags.get(src):
                try:
                    parts = str(tags[src].text[0]).split('/')
                    audio.tags[dst] = [(int(parts[0]), int(parts[1]) if len(parts)>1 else 0)]
                except (ValueError, OverflowError, IndexError):
                    pass
        covers = []
        for cover in tags.getall('APIC'):
            if cover.mime in {'image/jpeg', 'image/png'}:
                covers.append(MP4Cover(cover.data, imageformat=MP4Cover.FORMAT_PNG if cover.mime == 'image/png' else MP4Cover.FORMAT_JPEG))
        if covers:
            audio.tags['covr'] = covers
        if tags.get('TSRC'):
            audio.tags['----:com.apple.iTunes:ISRC'] = [str(tags['TSRC'].text[0]).encode('utf-8')]
        if tags.get('WOAS'):
            audio.tags['----:com.apple.iTunes:SPOTIFY_URL'] = [str(tags['WOAS'].url).encode('utf-8')]
    else:
        fields = {'TIT2':'TITLE', 'TPE1':'ARTIST', 'TPE2':'ALBUMARTIST', 'TALB':'ALBUM', 'TDRC':'DATE', 'TCON':'GENRE', 'TRCK':'TRACKNUMBER', 'TPOS':'DISCNUMBER', 'TSRC':'ISRC', 'TCOM':'COMPOSER'}
        for src, dst in fields.items():
            if tags.get(src):
                audio.tags[dst] = [str(x) for x in tags[src].text]
        if tags.get('WOAS'):
            audio.tags['SPOTIFY_URL'] = [str(tags['WOAS'].url)]
        pictures = []
        for cover in tags.getall('APIC'):
            pic = Picture()
            pic.type, pic.mime, pic.desc, pic.data = cover.type, cover.mime, cover.desc, cover.data
            pictures.append(pic)
        if fmt == 'flac':
            audio.clear_pictures()
            for pic in pictures:
                audio.add_picture(pic)
        elif pictures:
            audio.tags['METADATA_BLOCK_PICTURE'] = [base64.b64encode(pic.write()).decode('ascii') for pic in pictures]
    audio.save()


def export_audio(source: Path, target: Path, fmt: str, ffmpeg: str, bitrate='auto', metadata=None) -> None:
    """Encode a single file, verify it, then publish it without overwrite."""
    if fmt not in AUDIO_FORMATS or target.suffix.lower() != '.' + fmt:
        raise ValueError('Formato non supportato')
    validate_export_bitrate(fmt, bitrate)
    if source.suffix.lower() != '.mp3' or not source.is_file():
        raise ValueError('MP3 di origine non disponibile')
    if target.exists():
        raise FileExistsError(str(target))
    from mutagen.mp3 import MP3
    from mutagen import File
    original = MP3(source)
    if original.info.length <= 0:
        raise ValueError('MP3 senza audio')
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f'.{uuid.uuid4().hex}.{fmt}')
    try:
        if fmt == 'mp3' and bitrate == 'auto':
            # Keep the original encoded audio and tags, without a lossy generation.
            with source.open('rb') as src, temp.open('xb') as dst:
                shutil.copyfileobj(src, dst, length=1024*1024)
        else:
            options = AUDIO_FORMATS[fmt].copy()
            if fmt == 'mp3':
                options += ['-b:a', bitrate]
                # MPEG-1 rates are needed for the complete 128–320 kbps range.
                if original.info.sample_rate < 32000:
                    options += ['-ar', '44100']
            result = subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
                '-protocol_whitelist', 'file,pipe', '-i', str(source.resolve()), '-map', '0:a:0',
                '-map_metadata', '0', '-vn', '-threads', '1', *options, str(temp)],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace',
                timeout=600, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            if result.returncode:
                raise RuntimeError((result.stderr or 'FFmpeg non ha completato la conversione')[-500:])
        if fmt != 'mp3' or bitrate != 'auto' or metadata is not None:
            preserve_tags(source, temp, fmt, metadata)
        audio = File(temp)
        if audio is None or not audio.info or audio.info.length <= 0 or abs(audio.info.length-original.info.length) > 0.75:
            raise ValueError('Durata esportata non coerente con l’originale')
        if fmt == 'mp3' and bitrate != 'auto' and abs(audio.info.bitrate - int(bitrate[:-1])*1000) > 1000:
            raise ValueError('Encoded MP3 bitrate does not match the selected setting.')
        # The export directory is private to this operation. Use exclusive
        # creation even if an external user creates the destination meanwhile.
        try:
            os.link(temp, target)  # Atomic, no second copy on supported filesystems.
        except FileExistsError:
            raise
        except OSError:
            with temp.open('rb') as src, target.open('xb') as dst:
                try:
                    shutil.copyfileobj(src, dst, length=1024*1024)
                except BaseException:
                    dst.close()
                    target.unlink(missing_ok=True)
                    raise
    finally:
        temp.unlink(missing_ok=True)


def apply_text_tags(tags, song):
    from mutagen.id3 import TIT2, TPE1, TPE2, TALB, TRCK, TPOS, TDRC, TCON, TSRC
    def put(cls, value):
        if value is not None and value != '' and value != []:
            tags.setall(cls.__name__, [cls(encoding=3, text=value if isinstance(value, list) else [str(value)])])
    def number(n, total):
        return f'{n}/{total}' if n and total else str(n) if n else None
    put(TIT2, song.get('name'))
    put(TPE1, song.get('artists') or song.get('artist'))
    put(TPE2, song.get('album_artist'))
    put(TALB, song.get('album_name'))
    put(TRCK, number(song.get('track_number'), song.get('tracks_count')))
    put(TPOS, number(song.get('disc_number'), song.get('disc_count')))
    put(TDRC, song.get('date') or song.get('year'))
    put(TCON, song.get('genres'))
    put(TSRC, song.get('isrc'))
    if song.get('spotify_manifest_url'):
        from mutagen.id3 import WOAS
        tags.setall('WOAS', [WOAS(url=song['spotify_manifest_url'])])


def refresh_mp3_tags(path: Path, song: dict, *, expected_sha256=None, ffmpeg=None) -> str | None:
    """Refresh text tags on a verified MP3, never invoke a downloader or move a duplicate."""
    from mutagen.id3 import ID3, TIT2, TPE1, TPE2, TALB, TRCK, TPOS, TDRC, TCON, TSRC, APIC
    from mutagen.mp3 import MP3
    from urllib.parse import urlparse
    from urllib.request import urlopen
    def digest(file):
        with file.open('rb') as handle:
            return hashlib.file_digest(handle, 'sha256').hexdigest()
    def audio_hash(file):
        return subprocess.check_output([ffmpeg, '-v', 'error', '-nostdin', '-protocol_whitelist', 'file,pipe',
            '-i', str(file), '-map', '0:a:0', '-c:a', 'copy', '-f', 'hash', '-'],
            stderr=subprocess.PIPE, timeout=600, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    before = path.stat()
    if expected_sha256 is not None and (not ffmpeg or path.resolve() != path or digest(path) != expected_sha256):
        raise ValueError('Verified MP3 changed before tag refresh.')
    temp = path.with_name(f'.{uuid.uuid4().hex}.tmp')
    try:
        shutil.copy2(path, temp)
        if expected_sha256 is not None:
            if digest(temp) != expected_sha256:
                raise ValueError('Verified MP3 changed during copy.')
            encoded = audio_hash(temp)
        audio = MP3(temp)
        if audio.tags is None:
            audio.add_tags()
        tags = audio.tags
        apply_text_tags(tags, song)
        # Preserve source identity, comments and all existing artwork unless a
        # Spotify CDN image is successfully retrieved and recognized.
        cover_url = str(song.get('cover_url') or '')
        parsed = urlparse(cover_url)
        if expected_sha256 is None and parsed.scheme == 'https' and parsed.hostname in {'i.scdn.co', 'mosaic.scdn.co', 'image-cdn-ak.spotifycdn.com'}:
            try:
                with urlopen(cover_url, timeout=8) as response:
                    image = response.read(8 * 1024 * 1024 + 1)
                mime = 'image/jpeg' if image.startswith(b'\xff\xd8\xff') else 'image/png' if image.startswith(b'\x89PNG\r\n\x1a\n') else None
                if mime and len(image) <= 8 * 1024 * 1024:
                    tags.delall('APIC')
                    tags.add(APIC(encoding=3, mime=mime, type=3, desc='Cover', data=image))
            except Exception:
                pass  # Existing cover stays intact on network failure.
        audio.save()
        checked = MP3(temp)
        if abs(checked.info.length - audio.info.length) > 0.1:
            raise ValueError('Durata cambiata durante l’aggiornamento dei tag')
        if expected_sha256 is not None and (audio_hash(temp) != encoded or path.resolve() != path or digest(path) != expected_sha256):
            raise ValueError('Audio or verified MP3 changed; tags not published.')
        after = path.stat()
        if (before.st_dev, before.st_ino, before.st_mtime_ns, before.st_size) != (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_size):
            raise RuntimeError('File modificato durante l’aggiornamento; originale preservato')
        updated_digest = digest(temp) if expected_sha256 is not None else None
        os.replace(temp, path)
        return updated_digest
    finally:
        temp.unlink(missing_ok=True)
