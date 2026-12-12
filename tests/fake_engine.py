"""Fake whisper-server / llama-server for test_up."""
import json
import os
import socketserver
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

argv = sys.argv[1:]
if os.environ.get("FAKE_ENGINE_FAIL"):
    print("error: failed to load model 'broken.gguf'", flush=True)
    sys.exit(3)
host = argv[argv.index("--host") + 1]
port = int(argv[argv.index("--port") + 1])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply({"argv": argv, "pid": os.getpid()})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/inference":
            self.reply({"text": "hola a todos"})
        else:
            self.reply({"choices": [{"message": {"content": "hello everyone"}}]})


class Server(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer.server_bind asks DNS for this machine's name, which stalls on some Macs.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = host, port


server = Server((host, port), Handler)
print(f"listening on {host}:{port}", flush=True)
server.serve_forever()
