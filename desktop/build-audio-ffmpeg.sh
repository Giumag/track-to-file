#!/usr/bin/env bash
# Experimental Windows x64 native build; no binary publication.
set -euo pipefail
[[ ${MSYSTEM:-} == UCRT64 && $(uname -m) == x86_64 ]]
[[ $# == 1 && ! -e $1 ]]
recipe=$(realpath "$0")
mkdir -p "$1"
out=$(cd "$1" && pwd)
mkdir "$out/sources" "$out/evidence"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
prefix="$work/prefix"
mkdir "$prefix"
cp "$recipe" "$out/sources/"
export PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig" PKG_CONFIG_PATH=""
export CPPFLAGS="-I$prefix/include" LDFLAGS="-L$prefix/lib"
export CFLAGS=-O2
jobs=4
fetch() {
    curl --fail --location --retry 2 --proto '=https' --proto-redir '=https' "$1" -o "$out/sources/$2"
}
checked() {
    fetch "$1" "$2"
    (cd "$out/sources" && printf '%s  %s\n' "$3" "$2" | sha256sum --strict -c -)
}
# Signed upstream FFmpeg tarball, pinned full release-key fingerprint.
fetch https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz ffmpeg-9.1.tar.xz
fetch https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz.asc ffmpeg-9.1.tar.xz.asc
fetch https://ffmpeg.org/ffmpeg-devel.asc ffmpeg-devel.asc
export GNUPGHOME="$work/gnupg"
# The disposable parent was created by mktemp; MSYS2 on NTFS may reject chmod.
mkdir "$GNUPGHOME"
gpg --batch --import "$out/sources/ffmpeg-devel.asc"
gpg --batch --no-auto-key-retrieve --status-fd 1 --verify "$out/sources/ffmpeg-9.1.tar.xz.asc" "$out/sources/ffmpeg-9.1.tar.xz" > "$out/evidence/ffmpeg-signature.txt"
awk '$2=="VALIDSIG" {n++; if ($NF!="FCF986EA15E6E293A5644F10B4322F04D67658D8") bad=1} $2~/^(BADSIG|ERRSIG|EXPSIG|EXPKEYSIG|REVKEYSIG|KEYEXPIRED|SIGEXPIRED|KEYREVOKED|NO_PUBKEY)$/ {bad=1} END {exit !(n==1 && !bad)}' "$out/evidence/ffmpeg-signature.txt"
checked https://downloads.xiph.org/releases/ogg/libogg-1.3.6.tar.xz libogg-1.3.6.tar.xz 5c8253428e181840cd20d41f3ca16557a9cc04bad4a3d04cce84808677fa1061
checked https://downloads.xiph.org/releases/vorbis/libvorbis-1.3.7.tar.xz libvorbis-1.3.7.tar.xz b33cc4934322bcbf6efcbacf49e3ca01aadbea4114ec9589d1b1e9d20f72954b
checked https://downloads.xiph.org/releases/opus/opus-1.6.1.tar.gz opus-1.6.1.tar.gz 6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1
checked https://downloads.sourceforge.net/project/lame/lame/4.0/lame-4.0.tar.gz lame-4.0.tar.gz 3df5124d5ad3a98312ffd7ba6a9b36230e4f8a3e66d3ce0f425e336c32d216eb
(cd "$out/sources" && sha256sum -- *.tar.* ffmpeg-devel.asc build-audio-ffmpeg.sh > SHA256SUMS.txt)
pacman -Q > "$out/evidence/toolchain.txt"
gcc --version >> "$out/evidence/toolchain.txt"
for archive in "$out/sources/"*.tar.xz "$out/sources/"*.tar.gz; do
    tar -xf "$archive" -C "$work"
done
build_library() (
    cd "$work/$1"; shift
    ./configure --prefix="$prefix" --disable-shared --enable-static "$@"
    make -j"$jobs"
    make install
)
build_library libogg-1.3.6
build_library libvorbis-1.3.7 --with-ogg="$prefix"
build_library opus-1.6.1 --disable-extra-programs --disable-doc
build_library lame-4.0 --disable-frontend --disable-decoder
cd "$work/ffmpeg-9.1"
./configure --prefix="$prefix" --target-os=mingw32 --arch=x86_64 \
    --disable-autodetect --disable-network --disable-doc --disable-debug \
    --disable-shared --enable-static --disable-programs --enable-ffmpeg \
    --disable-everything --enable-libmp3lame --enable-libopus --enable-libvorbis \
    --enable-protocol=file,pipe --enable-indev=lavfi \
    --enable-demuxer=mp3,wav,flac,mov,ogg,aiff \
    --enable-muxer=mp3,wav,flac,ipod,ogg,opus,aiff \
    --enable-decoder=mp3,mp3float,pcm_s16le,pcm_s16be,flac,aac,opus,vorbis \
    --enable-encoder=libmp3lame,pcm_s16le,pcm_s16be,flac,aac,libopus,libvorbis \
    --enable-parser=mpegaudio,aac,flac,opus,vorbis \
    --enable-filter=sine,aresample,aformat,anull,atrim \
    --pkg-config-flags=--static --extra-cflags="-I$prefix/include" \
    --extra-ldflags="-L$prefix/lib -static"
make -j"$jobs" ffmpeg.exe
cp ffmpeg.exe "$out/ffmpeg.exe"
cp ffbuild/config.log config.h "$out/evidence/"
cp COPYING.LGPLv2.1 COPYING.LGPLv3 LICENSE.md "$out/evidence/"
mkdir "$out/evidence/licenses"
cp "$work/lame-4.0/COPYING" "$out/evidence/licenses/LAME-COPYING"
cp "$work/lame-4.0/LICENSE" "$out/evidence/licenses/LAME-LICENSE"
cp "$work/libogg-1.3.6/COPYING" "$out/evidence/licenses/libogg-COPYING"
cp "$work/libvorbis-1.3.7/COPYING" "$out/evidence/licenses/libvorbis-COPYING"
cp "$work/opus-1.6.1/COPYING" "$out/evidence/licenses/Opus-COPYING"
# Static runtime code can be present even without an imported toolchain DLL.
# Retain the notices from the exact installed MSYS2 packages, not upstream main.
for runtime in crt gcc libgcc libwinpthread; do
    license_dir="/ucrt64/share/licenses/$runtime"
    [[ -d "$license_dir" ]]
    cp -R "$license_dir" "$out/evidence/licenses/$runtime"
done
for notice in crt/COPYING.MinGW-w64-runtime.txt gcc/COPYING.RUNTIME gcc/COPYING3 libgcc/COPYING.RUNTIME libwinpthread/COPYING; do
    [[ -s "$out/evidence/licenses/$notice" ]]
done
./ffmpeg.exe -L > "$out/evidence/ffmpeg-license.txt" 2>&1
objdump -p "$out/ffmpeg.exe" | grep 'DLL Name:' > "$out/evidence/imports.txt"
# No MSYS2 or MinGW helper DLL should be required at runtime.
if grep -Ei 'DLL Name: (msys-|cygwin|libgcc|libwinpthread|libstdc\+\+|libogg|libvorbis|libopus|libmp3lame)' "$out/evidence/imports.txt"; then
    echo 'Unexpected non-system dynamic dependency' >&2; exit 1
fi
sha256sum "$out/ffmpeg.exe" > "$out/evidence/binary-sha256.txt"
wc -c < "$out/ffmpeg.exe" > "$out/evidence/binary-bytes.txt"
echo 'PASS: audio FFmpeg source assembly (native conversion tests still required)'
