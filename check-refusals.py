"""Count requests made by one libVLC open against an isolated local server."""
import argparse
import ctypes as c
from http.server import BaseHTTPRequestHandler, HTTPServer
from itertools import product
import os
from pathlib import Path
import tempfile
import time


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.seen.append((self.path, self.request_version))
        status = self.server.status
        if self.path == '/redirect.ts':
            status = 302
        elif self.path == '/legacy.ts' and self.request_version == 'HTTP/1.1':
            status = 505
        self.send_response(status)
        if status == 302:
            self.send_header('Location', '/denied.ts')
        if status == 429:
            self.send_header('Retry-After', '60')
        self.send_header('Connection', 'close')
        self.send_header('Content-Length', '0')
        self.end_headers()


def check(framework):
    vlc = c.CDLL(str(framework / 'VLCKit'))
    p, i, s = c.c_void_p, c.c_int, c.c_char_p

    def api(name, result, *args):
        function = getattr(vlc, 'libvlc_' + name)
        function.restype = result
        function.argtypes = args
        return function

    options = [b'--intf=dummy', b'--vout=dummy', b'--aout=dummy', b'--keystore=memory',
               b'--ignore-config', b'--quiet', b'--no-media-library']
    instance = api('new', p, i, p)(len(options), (s * len(options))(*options))
    if not instance:
        raise RuntimeError('Cannot initialize VLC')

    def test(version, status, path, expected):
        Handler.protocol_version = version
        server.status = status
        server.seen = []
        url = f'http://127.0.0.1:{server.server_port}{path}'
        media = api('media_new_location', p, p, s)(instance, url.encode())
        if not media:
            raise RuntimeError('Could not open fixture')
        api('media_add_option', None, p, s)(media, b':http-reconnect')
        player = api('media_player_new_from_media', p, p)(media)
        if not player:
            api('media_release', None, p)(media)
            raise RuntimeError('Could not create player')
        try:
            if api('media_player_play', i, p)(player):
                raise RuntimeError('Cannot start local test')
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                server.handle_request()
                if api('media_player_get_state', i, p)(player) in (6, 7):  # Ended or Error
                    break
            else:
                raise RuntimeError(f'No terminal state for {status} {path}')
        finally:
            api('media_player_stop', None, p)(player)
            api('media_player_release', None, p)(player)
            api('media_release', None, p)(media)
        print(version, status, path, server.seen, flush=True)
        return server.seen == expected

    try:
        with HTTPServer(('127.0.0.1', 0), Handler) as server:
            server.timeout = .05
            failures = 0
            for version, status, ext in product(['HTTP/1.1', 'HTTP/1.0'], [401, 403, 404, 410, 429], ['ts', 'm3u8', 'mp4']):
                path = '/denied.' + ext
                failures += not test(version, status, path, [(path, 'HTTP/1.1')])
            # Preserve actual redirects and the legacy fallback on a version mismatch.
            failures += not test('HTTP/1.1', 403, '/redirect.ts',
                                 [('/redirect.ts', 'HTTP/1.1'), ('/denied.ts', 'HTTP/1.1')])
            failures += not test('HTTP/1.1', 403, '/legacy.ts',
                                 [('/legacy.ts', 'HTTP/1.1'), ('/legacy.ts', 'HTTP/1.0')])
            if failures:
                raise RuntimeError(f'{failures} HTTP request counts or sequences differed')
    finally:
        api('release', None, p)(instance)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('framework', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='streamora-refusals-') as home:
        os.environ.update(HOME=home, CFFIXED_USER_HOME=home)
        check(args.framework.resolve())
