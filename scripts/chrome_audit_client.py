"""Small local DevTools client for the responsive audit; no extra dependencies."""
import base64
import json
import os
import socket
import struct
import time
from urllib.parse import urlsplit
from urllib.request import urlopen


class ChromeAuditClient:
    def __init__(self, port):
        deadline = time.monotonic() + 15
        while True:
            try:
                with urlopen(f'http://127.0.0.1:{port}/json', timeout=1) as response:
                    tabs = json.load(response)
                target = next(tab for tab in tabs if tab['type'] == 'page')
                break
            except (OSError, StopIteration):
                if time.monotonic() >= deadline:
                    raise RuntimeError('Headless Chrome did not start.')
                time.sleep(.1)
        url = urlsplit(target['webSocketDebuggerUrl'])
        self.socket = socket.create_connection((url.hostname, url.port), timeout=15)
        token = base64.b64encode(os.urandom(16)).decode()
        self.socket.sendall((f'GET {url.path} HTTP/1.1\r\nHost: {url.netloc}\r\n'
                            f'Upgrade: websocket\r\nConnection: Upgrade\r\n'
                            f'Sec-WebSocket-Key: {token}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        headers = b''
        while not headers.endswith(b'\r\n\r\n'):
            headers += self.read(1)
        if not headers.startswith(b'HTTP/1.1 101'):
            raise RuntimeError(headers.decode(errors='replace'))
        self.sequence = 0

    def read(self, length):
        data = b''
        while len(data) < length:
            chunk = self.socket.recv(length - len(data))
            if not chunk:
                raise RuntimeError('DevTools socket closed.')
            data += chunk
        return data

    def send(self, data, opcode=1):
        mask = os.urandom(4)
        size = len(data)
        header = bytes([0x80 | opcode])
        if size < 126:
            header += bytes([0x80 | size])
        elif size < 65536:
            header += bytes([0x80 | 126]) + struct.pack('!H', size)
        else:
            header += bytes([0x80 | 127]) + struct.pack('!Q', size)
        self.socket.sendall(header + mask + bytes(value ^ mask[i % 4] for i, value in enumerate(data)))

    def receive(self):
        message = b''
        while True:
            first, second = self.read(2)
            size = second & 0x7f
            if size == 126:
                size = struct.unpack('!H', self.read(2))[0]
            elif size == 127:
                size = struct.unpack('!Q', self.read(8))[0]
            mask = self.read(4) if second & 0x80 else None
            payload = self.read(size)
            if mask:
                payload = bytes(value ^ mask[i % 4] for i, value in enumerate(payload))
            if first & 0xf == 9:
                self.send(payload, 10)
                continue
            if first & 0xf == 8:
                raise RuntimeError('DevTools closed the connection.')
            message += payload
            if first & 0x80:
                return json.loads(message)

    def command(self, method, **params):
        self.sequence += 1
        self.send(json.dumps({'id': self.sequence, 'method': method, 'params': params}).encode())
        while True:
            message = self.receive()
            if message.get('id') == self.sequence:
                if 'error' in message:
                    raise RuntimeError(message['error'])
                return message.get('result', {})

    def evaluate(self, expression):
        result = self.command('Runtime.evaluate', expression=expression, returnByValue=True)
        if result.get('exceptionDetails'):
            raise RuntimeError(result['exceptionDetails'])
        return result.get('result', {}).get('value')

    def close(self):
        self.socket.close()
