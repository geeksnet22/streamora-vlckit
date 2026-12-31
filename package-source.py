"""Keep only the pinned build inputs and notices in the local companion archive."""
from pathlib import Path
import gzip
import hashlib
import io
import re
import tarfile
import tempfile

scripts = Path(__file__).resolve().parent
work = Path.cwd()
arch = Path('arch').read_text().strip()
if arch not in ('x86_64', 'arm64'):
    raise SystemExit('Unexpected Mac architecture')
files = {}


def include(name, path):
    if not path.is_file() or path.is_symlink() or name in files:
        raise ValueError(name)
    files[name] = path


def digest(value):
    checksum = hashlib.sha256()
    if isinstance(value, bytes):
        checksum.update(value)
    else:
        with value.open('rb') as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                checksum.update(chunk)
    return checksum.hexdigest()


def sums(names, prefix=''):
    return ''.join(f'{digest(files[name])}  {name[len(prefix):]}\n' for name in sorted(names))


# Never copy a development directory recursively. WORK may contain app data.
driver = (scripts / 'build.sh').read_text()
pins = re.findall(r'fetch (upstream/\w+\.tar\.gz) \S+\s*\\\s*([0-9a-f]{64})', driver)
if {name for name, _ in pins} != {'upstream/kit.tar.gz', 'upstream/vlc.tar.gz', 'upstream/gas.tar.gz'}:
    raise SystemExit('Check the VLCKit source pins')
for name, expected in pins:
    include(name, Path(name))
    if digest(files[name]) != expected:
        raise SystemExit(f'Unexpected source archive {name}')
if arch == 'x86_64':
    tools = Path('kit/libvlc/vlc/extras/tools/SHA512SUMS').read_text().splitlines()
    for name in ('nasm-2.14.tar.gz', 'yasm-1.3.0.tar.gz'):
        path = Path('tools') / name
        include(str(path), path)
        if [hashlib.sha512(path.read_bytes()).hexdigest(), name] not in [line.split() for line in tools]:
            raise SystemExit(f'Unexpected assembler source {name}')
for path in Path('kit/libvlc/vlc/contrib/tarballs').glob('*.tar.*'):
    include('contrib/' + path.name, path)
contrib = sums([name for name in files if name.startswith('contrib/')], 'contrib/')
if digest(contrib.encode()) != 'f8282679be3753f591e0d5bcf11b21c847af77b932ca5382c7dfc726e1718540':
    raise SystemExit('Check the exact VLC dependency source set')
for name in ('build.sh', 'configure.py', 'package-source.py', 'check-audio.py', 'check-refusals.py'):
    include(name, scripts / name)
include('COPYING.LIB', Path('kit/COPYING'))
include('VLC-AUTHORS', Path('kit/libvlc/vlc/AUTHORS'))
notice = """Streamora uses VLCKit 3.7.3 by VideoLAN and contributors under the GNU
Lesser General Public License, version 2.1 or later. See COPYING.LIB.
On 29 December 2026 Streamora adapted the Mac build, enabled the MLP
parser and MLP and TrueHD decoders, and stopped redundant HTTP opens
after definitive server refusals. On 31 December 2026 Streamora excluded
eight GPL plug-ins from the Mac framework. The corresponding source archive
includes upstream notices and dependency sources, patches, and build
instructions. Individual dependencies retain their own licenses.
"""
instructions = f"""
This archive is for macOS {arch}. It includes the VLCKit patches for
VLC 79128878 and Streamora's changes in configure.py and build.sh.
Use a Mac with Xcode, Python 3, git and Homebrew tools autoconf, automake,
libtool, gettext, bison, m4, pkg-config, cmake, meson and ninja.
From the extracted directory run

    shasum -a 256 -c SHA256SUMS
    export WORK=$(mktemp -d /tmp/streamora-kit.XXXXXXXX)
    export ARCH={arch}
    cp -R upstream contrib "$WORK/"
    if [ -d tools ]; then cp -R tools "$WORK/"; fi
    for step in prepare tools core framework; do
        bash build.sh "$step" || exit 1
    done

The rebuilt framework is in $WORK/Derived/Build/Products/Release.
"""
files['NOTICE.txt'] = notice.encode()
files['README.txt'] = instructions.encode()
files['SHA256SUMS'] = sums(list(files)).encode()
stem = 'VLCKit-3.7.3-macOS-' + arch + '-source'
target = work / (stem + '.tar.gz')
with tempfile.TemporaryDirectory(dir=work) as temp:
    archive = Path(temp) / target.name
    with gzip.GzipFile(archive, 'wb', compresslevel=1, mtime=0) as compressed, \
            tarfile.open(fileobj=compressed, mode='w|') as tar:
        for name, value in sorted(files.items()):
            item = tarfile.TarInfo(stem + '/' + name)
            item.size = len(value) if isinstance(value, bytes) else value.stat().st_size
            item.mode = 0o755 if name.endswith('.sh') else 0o644
            with (io.BytesIO(value) if isinstance(value, bytes) else value.open('rb')) as source:
                tar.addfile(item, source)
    archive.replace(target)
(work / 'NOTICE.txt').write_text(notice)
checksum = digest(target)
(work / 'VLCSources.sha256').write_text(f'{checksum}  {target.name}\n')
print(target.name, checksum)
