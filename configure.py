"""Adjust only VLCKit 3.7.3/VLC 79128878, in an isolated source directory."""
from pathlib import Path


def replace(path, old, new):
    source = path.read_text()
    if source.count(old) != 1:
        raise ValueError(f'Check pinned source in {path} before replacing {old!r}')
    path.write_text(source.replace(old, new))


vlc = Path('libvlc/vlc')
rules = vlc / 'contrib/src'
ffmpeg = rules / 'ffmpeg/rules.mak'
# Upstream VLCKit's 0003 patch removes both. TrueHD also needs the MLP parser
# at FFmpeg configure time. VLC still handles the demux and packetizer.
replace(ffmpeg, '--disable-decoder=mlp', '--enable-decoder=mlp,truehd')
replace(ffmpeg, '--disable-parser=mlp', '--enable-parser=mlp')

# Build only the Mac target. Keep host-side libraries out of pkg-config and
# handle x86_64 as a Mac device, never as an iOS simulator. Link each arch
# independently so one architecture cannot silently lose its native modules.
driver = Path('buildMobileVLCKit.sh')
source = driver.read_text()
source = source[:source.index('    info "Building tools"')] + '    :\n' + source[source.index('fi\n\nbuildLibVLC()'):]
source = source[:source.index('info "all done"')] + 'exit 0\n'
driver.write_text(source.replace('BUILD_SIMULATOR=yes', 'BUILD_SIMULATOR=no'))
replace(driver, 'SDK_MIN=10.9', 'SDK_MIN=13.0')
replace(driver, 'local buildPlatform=""\n            if [ "$PLATFORM" = "iphonesimulator" ]; then',
        'local buildPlatform=""\n            if [ "$MACOS" = yes ]; then\n'
        '                buildPlatform="OS"\n            elif [ "$PLATFORM" = "iphonesimulator" ]; then')
replace(driver, 'if (! is_simulator_arch $arch);then', 'if [ "$MACOS" != yes ] && ! is_simulator_arch $arch; then')
replace(driver, 'EXTRA_LDFLAGS="-arch ${ACTUAL_ARCH}"',
        'EXTRA_LDFLAGS="-arch ${ACTUAL_ARCH} -isysroot ${SDKROOT} -mmacosx-version-min=${SDK_MIN}"')
replace(driver, '    ${VLCROOT}/configure ', '    PKG_CONFIG_LIBDIR=/dev/null ${VLCROOT}/configure ')
replace(driver, '--disable-vlm', '--disable-ncurses --disable-vlm')
# No Chromecast encoder, outbound stream or second AV1 implementation.
replace(driver, '--disable-disc', '--disable-protobuf --disable-sout --disable-aom --disable-disc')
source = driver.read_text().replace('make fetch -j$MAKE_JOBS', 'make fetch -j4')
driver.write_text(source.replace('make -j$MAKE_JOBS >', 'make -j$MAKE_JOBS MESON_BUILD=-j2 >', 1))

# These are single-architecture Release builds in private scratch space.
# Keep the installed static archives and the decoder receipts, but avoid
# carrying every dependency's duplicate object files into the final link.
replace(driver, '    EXTRA_CFLAGS+=" -g"', '    EXTRA_CFLAGS+=" -g0"')
replace(driver, '    spopd # ${VLCROOT}/contrib', '''
    if [ "$PWD" = "${VLCROOT}/contrib/${OSSTYLE}${PLATFORM}-${ARCH}" ]; then
        find . -type f -name '*.o' -delete
    fi
    spopd # ${VLCROOT}/contrib''')
replace(driver, '    cp -R "${VLCROOT}/contrib/', '    cp -cR "${VLCROOT}/contrib/')

# Current Clang and automake need these compatibility flags for legacy contribs.
for name in ('flac', 'mpg123'):
    flags = name.upper() + '_CFLAGS := $(CFLAGS)'
    replace(rules / name / 'rules.mak', flags + '\n', flags + ' -std=gnu11\n')
replace(rules / 'smb2/rules.mak', '$(HOSTVARS) ./configure', '$(HOSTVARS) CFLAGS="$(CFLAGS) -std=gnu11" ./configure')
replace(vlc / 'm4/dolt.m4', '--tag=CC|--tag=CXX)', '--tag=CC|--tag=CXX|--tag=OBJC)')
# libvpx only supplies decoding when --disable-sout is in the contrib build.
vpx = vlc / 'modules/codec/vpx.c'
vpx.write_text(vpx.read_text().replace('#ifdef ENABLE_SOUT', '#undef ENABLE_SOUT\n#ifdef ENABLE_SOUT', 1))
main = rules / 'main.mak'
for variable in ('CFLAGS', 'CXXFLAGS'):
    assignment = f'{variable} := $({variable})'
    replace(main, assignment + ' -g -O2', assignment + ' -g0 -O2')
main.write_text(main.read_text().replace('http://downloads.videolan.org', 'https://download.videolan.org'))

# VLC 3 treats VLC_EGENERIC as permission to try a second access module.
# After a definitive rejection this would send the same request as ICY.
# VLC_ETIMEOUT ends module selection, as in the pinned SMB access module.
# Leave the URL unchanged so access_New treats this as failure, not redirect.
# Preserve Digest challenge handling in the legacy HTTP module.
http = vlc / 'modules/access/http/access.c'
replace(http, '#include "resource.h"', '#include "message.h"\n#include "resource.h"')
error = '        msg_Err(access, "HTTP %d error", status);'
replace(http, error, error + '''
        if (status == 403 || status == 404 || status == 410 || status == 429 ||
            (status == 401 && vlc_http_msg_get_header(sys->resource->response,
                                                    "WWW-Authenticate") == NULL))
            ret = VLC_ETIMEOUT;''')

# Exclude these eight GPL modules from the list of built-ins. Match
# entire archive names so VLC's dummy video/audio outputs still work.
replace(driver, '    output_livehttp\n    "', '''    output_livehttp
    libdolby_surround_decoder_plugin.a
    libmono_plugin.a
    libdummy_plugin.a
    libsyslog_plugin.a
    libvod_rtsp_plugin.a
    libstream_out_cycle_plugin.a
    libstream_out_rtp_plugin.a
    librotate_plugin.a
    "''')
