# Streamora VLCKit for macOS

[Download the source packages](https://github.com/geeksnet22/streamora-vlckit/releases/tag/mac-3.7.3-2) for the customized VLCKit 3.7.3 framework. Select the arm64 or x86_64 source tarball. Each includes the pinned upstream inputs, dependencies, patches, change notices, checksums and build instructions. The small automatic GitHub source downloads contain the scripts only.

The second revision excludes eight GPL plug-ins from the linked module list. The earlier development archives contain their upstream sources under the terms in [COPYING](COPYING).

The Mac build enables MLP parsing, TrueHD and MLP decoding and avoids a redundant request on definitive HTTP refusals. See [NOTICE.txt](NOTICE.txt) and [COPYING.LIB](COPYING.LIB) for the VideoLAN attribution and LGPL 2.1 terms. Dependencies retain their own licenses.

## Rebuild

Verify the downloaded package against SHA256SUMS. Unpack it and follow README.txt inside. The build uses a temporary directory outside any checkout. Build each architecture separately. To combine the two framework executables use xcrun lipo -create with the two inputs and -output pointing to VLCKit in a copy of the framework.

## Decoder checks

The decoder.tar.gz asset contains the unsigned arm64 decoder built with generic compiler user and host names. It contains no application. The workflow verifies checksums and runs local playback and HTTP refusal checks. On a Mac with Python 3 and FFmpeg with x264 and x265 support, unpack that archive in this repository and run the following.

```sh
python3 fixtures.py fixtures
python3 check-audio.py VLCKit.framework fixtures
python3 check-refusals.py VLCKit.framework
```

The generated clips check decoding, track selection and seeking with measured stereo PCM output. They do not test a physical audio receiver.
