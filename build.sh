#!/bin/bash
# Run each architecture in its own private WORK. Never modify Pods or a signed app.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
cd "${WORK:?Set WORK to a private temporary directory}"
export WORK="$PWD"
if [[ "$WORK" == *" "* ]] || git rev-parse --git-dir >/dev/null 2>&1; then
  echo 'Use a short WORK outside any checkout with no whitespace' >&2
  exit 2
fi
arch=${ARCH:-$(uname -m)}
case "$arch" in
  arm64) cpu=aarch64 ;;
  x86_64) cpu=x86_64 ;;
  *) exit 2 ;;
esac
fetch() {
  if [[ ! -s $1 ]]; then
    curl -fsSL --retry 2 --max-time 180 "$2" -o "$1.tmp"
    mv "$1.tmp" "$1"
  fi
  echo "$3  $1" | shasum -a "$4" --check
}

prepare() {
  mkdir kit bin
  mkdir -p upstream tools
  fetch upstream/kit.tar.gz https://codeload.github.com/videolan/vlckit/tar.gz/refs/tags/3.7.3 \
    94b830a66849c09bfe8ada0682b1b681e581d8cb0022d165ca64fa0bdb0761ac 256
  fetch upstream/vlc.tar.gz https://codeload.github.com/videolan/vlc/tar.gz/79128878 \
    7d41aa364f4f5e25d8e4b447f1a87caedfbd96973e071f642ba455e9f45df8cf 256
  fetch upstream/gas.tar.gz https://download.videolan.org/pub/contrib/gas-preprocessor/gas-preprocessor-72887b9.tar.gz \
    424623aa97ff6e6ebd79dea81346a9f53df69754b2b97ed3d9b2b9baccb8490b 256
  tar xf upstream/gas.tar.gz -C bin --strip-components 1 gas-preprocessor-72887b9/gas-preprocessor.pl
  chmod +x bin/gas-preprocessor.pl
  tar xzf upstream/kit.tar.gz -C kit --strip-components 1
  grep -q '^TESTEDHASH="79128878"' kit/buildMobileVLCKit.sh
  mkdir -p kit/libvlc/vlc
  tar xzf upstream/vlc.tar.gz -C kit/libvlc/vlc --strip-components 1
  (
    cd kit/libvlc/vlc
    for patch in ../patches/*.patch; do git apply --whitespace=nowarn "$patch"; done
    echo 79128878 >src/revision.txt
  )
  # Optional offline cache. VLC verifies each dependency against its pinned checksum.
  if [[ -d contrib ]]; then
    mkdir -p kit/libvlc/vlc/contrib/tarballs
    cp -cp contrib/*.tar.* kit/libvlc/vlc/contrib/tarballs/
  fi
  if [[ "$arch" = x86_64 ]]; then
    local sums=kit/libvlc/vlc/extras/tools/SHA512SUMS
    fetch tools/nasm-2.14.tar.gz https://www.nasm.us/pub/nasm/releasebuilds/2.14/nasm-2.14.tar.gz \
      "$(awk '$2=="nasm-2.14.tar.gz" {print $1}' "$sums")" 512
    fetch tools/yasm-1.3.0.tar.gz https://www.tortall.net/projects/yasm/releases/yasm-1.3.0.tar.gz \
      "$(awk '$2=="yasm-1.3.0.tar.gz" {print $1}' "$sums")" 512
  fi
  cd kit
  python3 "$here/configure.py"
  echo "$arch" >../arch
  (cd "$here" && shasum -a 256 build.sh configure.py) >../VLCInputs.sha256
}

case "${1:-}" in
  prepare) prepare; exit ;;
  tools|core|framework|source) test "$(cat arch)" = "$arch" ;;
  *) echo 'Choose prepare, tools, core, framework or source' >&2; exit 2 ;;
esac

# Reject stale prepared trees when the native configuration has changed.
(cd "$here" && shasum -a 256 --check "$WORK/VLCInputs.sha256")
prefix=$(brew --prefix)
export VLC_PATH="$WORK/bin:$prefix/opt/bison/bin:$prefix/opt/m4/bin:$prefix/opt/libtool/libexec/gnubin:$prefix/opt/gettext/bin:$prefix/bin"
export CMAKE_POLICY_VERSION_MINIMUM=3.5 MAKE_JOBS=${MAKE_JOBS:-3}
export PATH="$VLC_PATH:/usr/bin:/bin:/usr/sbin:/sbin"
case "$1" in
  tools)
    if [[ "$arch" = x86_64 ]]; then
      for tool in nasm-2.14 yasm-1.3.0; do
        if [[ ! -x "bin/${tool%-*}" ]]; then
          tar xzf "tools/$tool.tar.gz" -C tools
          (cd "tools/$tool" && CFLAGS="-O2 -std=gnu11" ./configure --prefix="$WORK" && make -j"$MAKE_JOBS" && make install)
        fi
      done
    fi ;;
  core)
    # Export the same macOS SDK to the contrib makefiles as to the VLC driver.
    export VLC_COMPILE_BY=builder VLC_COMPILE_HOST=macos
    export SDKROOT="$(xcrun --sdk macosx --show-sdk-path)"
    cd kit
    /bin/sh buildMobileVLCKit.sh -x -a "$cpu" -n -v ;;
  source)
    python3 "$here/package-source.py" ;;
  framework)
    cd kit
    avcodec=libvlc/vlc/contrib/MacOSX-$cpu/ffmpeg/libavcodec
    grep -Fq '&ff_truehd_decoder,' "$avcodec/codec_list.c"
    grep -Fq '&ff_mlp_decoder,' "$avcodec/codec_list.c"
    grep -Fq '&ff_mlp_parser,' "$avcodec/parser_list.c"
    generated=Resources/MobileVLCKit/vlc-plugins-MacOSX
    for module in avcodec mkv packetizer_mlp videotoolbox; do
      grep -q "/lib${module}_plugin.a " "$generated.xcconfig"
    done
    if grep -q '^int  (' "$generated.h"; then echo 'Unresolved VLC module entry' >&2; exit 1; fi
    xcodebuild -project VLCKit.xcodeproj -scheme VLCKit -sdk macosx -configuration Release \
      -destination 'generic/platform=macOS' -derivedDataPath "$WORK/Derived" "ARCHS=$arch" \
      MACOSX_DEPLOYMENT_TARGET=13.0 CODE_SIGNING_ALLOWED=NO COMPILER_INDEX_STORE_ENABLE=NO \
      GCC_GENERATE_DEBUGGING_SYMBOLS=NO -jobs 3 -quiet build
    product="$WORK/Derived/Build/Products/Release/VLCKit.framework"
    nm "$product/VLCKit" >"$WORK/symbols"
    if grep -Eq '_vlc_entry__(audio_filter_channel_mixer_(dolby|mono)|control_dummy|logger_syslog|misc_rtsp|stream_out_(cycle|libstream_out_rtp)|video_filter_rotate)$' "$WORK/symbols" ||
       LC_ALL=C grep -aq 'Licensed under the terms of the GNU General Public License' "$product/VLCKit"; then
        echo 'Unexpected GPL plugin in VLCKit' >&2
        exit 1
    fi
    for codec in mlp truehd aac ac3 eac3; do grep -q "_ff_${codec}_decoder$" "$WORK/symbols"; done
    (cd "$product" && shasum -a 256 VLCKit) >"$WORK/VLCKit.sha256"
    echo "Built $product for $arch" ;;
esac
