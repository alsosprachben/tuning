#!/usr/bin/env python3
"""THE EXPORTS SERVED TO A DEVELOPMENT INSTALL (ios/main.mm's dev fetch): the
.nvx files in one folder over HTTP on the home network, with byte ranges, so
the phone's download resumes where a dropped Wi-Fi connection left it (a
1.3 GB devicectl copy into Documents drops at about a minute). Development
only: a store build carries its exports or gets them from Apple's hosting.
    python3 examples/nvx_serve.py [DIR (~/nvx)] [--port=8765]
GET/HEAD /NAME.nvx: the file (200, or 206 for "Range: bytes=A-[B]"), its
Last-Modified and an ETag of its size and time (URLSession's resume needs
one); nothing but *.nvx in DIR itself."""
import email.utils
import http.server
import os
import re
import socketserver
import sys

ROOT = os.path.expanduser("~/nvx")
CHUNK = 1 << 20


class H(http.server.BaseHTTPRequestHandler):
    def _file(self):
        name = self.path.split("?", 1)[0].lstrip("/")
        if "/" in name or not name.endswith(".nvx"):
            return None
        p = os.path.join(ROOT, name)
        return p if os.path.isfile(p) else None

    def _head(self, send_body):
        p = self._file()
        if not p:
            self.send_error(404)
            return
        st = os.stat(p)
        size = st.st_size
        etag = '"%x-%x"' % (size, int(st.st_mtime))
        a, b, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d+)-(\d*)$", self.headers.get("Range", ""))
        if m and (not self.headers.get("If-Range") or self.headers.get("If-Range") == etag):
            a = int(m.group(1))
            b = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            if a >= size:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.end_headers()
                return
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", email.utils.formatdate(st.st_mtime, usegmt=True))
        self.send_header("Content-Length", str(b - a + 1))
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, size))
        self.end_headers()
        if not send_body:
            return
        with open(p, "rb") as f:
            f.seek(a)
            left = b - a + 1
            while left > 0:
                buf = f.read(min(CHUNK, left))
                if not buf:
                    break
                try:
                    self.wfile.write(buf)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(buf)

    def do_HEAD(self):
        self._head(False)

    def do_GET(self):
        self._head(True)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv):
    global ROOT
    opt = {a[2:].split("=", 1)[0]: a.split("=", 1)[1] for a in argv if a.startswith("--") and "=" in a}
    args = [a for a in argv if not a.startswith("--")]
    if args:
        ROOT = os.path.expanduser(args[0])
    port = int(opt.get("port", 8765))
    print("serving %s/*.nvx on port %d" % (ROOT, port), flush=True)
    S(("", port), H).serve_forever()


if __name__ == "__main__":
    main(sys.argv[1:])
