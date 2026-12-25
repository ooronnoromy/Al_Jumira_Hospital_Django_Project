"""Receives punches from attendance devices over WebSocket: python manage.py device_server

A separate process from the website. The device connects to wss://<host>/device/<secret> and talks JSON, the
"WebSocket + JSON" protocol of AiFace/TM style devices. Only the few messages needed for attendance are used:
  device: {"cmd": "reg", "sn": ...}                    server: {"ret": "reg", ...}, then settime
  device: {"cmd": "sendlog", "record": [...]}          server: {"ret": "sendlog", "result": true, ...}
  server: {"cmd": "getalllog", "stn": true, ...}       device: pages of 20 records
Rules learned from real devices (github.com/xtaxx12/aiface-websocket-python, docs/PROTOCOL.md):
- The sendlog answer deletes the punches in the device, so it is sent only after they are saved. Without an
  answer the device sends them again. The answer has exactly these four fields; repeating logindex starts a loop.
- Many devices do not answer WebSocket pings, so silence is judged by their answers to settime instead.
Another protocol only needs another version of Connection.
"""
import asyncio
import json
import logging
import time
from datetime import timedelta
from http import HTTPStatus

from asgiref.sync import sync_to_async
from django.db import close_old_connections
from django.utils import timezone
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from . import hr_devices

logger = logging.getLogger('django')
TALK_EVERY = 600            # seconds; also keeps the device clock right
SETTLE = 5                  # let the device send what it kept before asking for anything
SILENT_AFTER = 1500         # no message at all: the connection is dead
HISTORY_EVERY = 6 * 3600    # ask again for the last days, in case the device forgot to send something
HISTORY_DAYS = 2
MAX_PAGES = 500
MAX_MESSAGE = 4 * 1024 * 1024
_history = {}               # device id: when its history was last asked for


@sync_to_async  # one thread for all database work, so punches are saved one batch at a time
def database(work, *args, **options):
    close_old_connections()
    try:
        return work(*args, **options)
    finally:
        close_old_connections()


def cloud_time():
    return timezone.localtime().strftime('%Y-%m-%d %H:%M:%S')


async def door(connection, request):
    """Before the WebSocket opens: health check, and nobody gets in without a known address."""
    path = request.path.split('?')[0].rstrip('/')
    if path == '/healthz':
        return connection.respond(HTTPStatus.OK, 'ok')
    try:
        connection.device_key = await database(hr_devices.find_device, path[8:]) if path.startswith('/device/') else None
    except Exception:
        logger.exception('Attendance device check failed')
        return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, 'Try again later')
    return None if connection.device_key else connection.respond(HTTPStatus.FORBIDDEN, 'Unknown device address')


class Connection:
    def __init__(self, socket):
        self.socket, self.key, self.serial = socket, socket.device_key, ''
        self.heard, self.pages, self.registered = time.monotonic(), 0, False

    async def send(self, **message):
        await self.socket.send(json.dumps(message))

    async def run(self):
        helper = asyncio.create_task(self.keep_talking())
        try:
            async for raw in self.socket:
                self.heard = time.monotonic()
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(message, dict) and not await self.answer(message):
                    logger.warning('Attendance device %s refused: switched off, or another device uses its address', self.key[0])
                    await self.socket.close(1008, 'Not allowed')
                    return
        except ConnectionClosed:
            pass
        except Exception:
            # Nothing was answered, so the device keeps its punches and connects again.
            logger.exception('Attendance device %s: connection stopped', self.key[0])
            await self.socket.close(1011, 'Try again')
        finally:
            helper.cancel()

    async def answer(self, message):
        self.serial = str(message.get('sn') or self.serial).replace('\0', '').strip()[:64]
        info = message.get('devinfo')
        model = str(info.get('modelname') or '').replace('\0', '') if isinstance(info, dict) else ''
        if not await database(hr_devices.seen, self.key, self.serial, model):
            return False
        kind = message.get('cmd') or message.get('ret')
        records = message.get('record')
        records = records if isinstance(records, list) else []
        if kind == 'reg':
            await self.send(ret='reg', sn=self.serial, result=True, cloudtime=cloud_time(), tryseconds=120, nosenduser=True, nosendlog=0)
            await self.send(cmd='settime', cloudtime=cloud_time())
            self.registered = True
        elif kind == 'sendlog':
            await database(hr_devices.save_punches, self.key[0], records)
            await self.send(ret='sendlog', result=True, cloudtime=cloud_time(), access=1)
            await apply()
        elif kind == 'getalllog' and self.pages:
            await self.history_page(message, records)
        elif kind == 'senduser':  # never wanted (nosenduser): answered so the device goes on, not kept
            await self.send(ret='senduser', sn=self.serial, result=True, cloudtime=cloud_time())
        return True

    async def history_page(self, message, records):
        await database(hr_devices.save_punches, self.key[0], records)
        total, upto = message.get('count'), message.get('to')
        done = isinstance(total, int) and isinstance(upto, int) and upto >= total
        if records:
            await self.send(ret='getalllog', sn=self.serial, result=True)
        if records and not done and self.pages < MAX_PAGES:
            self.pages += 1
            await asyncio.sleep(0.2)  # the device is still recognising faces
            await self.send(cmd='getalllog', stn=False)
        else:
            self.pages = 0
            await apply()

    async def keep_talking(self):
        try:
            await asyncio.sleep(SETTLE)
            while True:
                if time.monotonic() - self.heard > SILENT_AFTER:
                    await self.socket.close(1001, 'No answer')
                    return
                if self.registered:
                    await self.send(cmd='settime', cloudtime=cloud_time())
                    if time.monotonic() - _history.get(self.key, -HISTORY_EVERY) >= HISTORY_EVERY:
                        _history[self.key], self.pages = time.monotonic(), 1
                        today = timezone.localdate()
                        await self.send(**{'cmd': 'getalllog', 'stn': True, 'from': str(today - timedelta(days=HISTORY_DAYS)), 'to': str(today)})
                await asyncio.sleep(TALK_EVERY if self.registered else SETTLE)
        except ConnectionClosed:
            pass


async def apply(recheck=False):
    """The punches are safe already, so a problem here is only logged; the next round tries again."""
    try:
        await database(hr_devices.apply_punches, recheck=recheck)
    except Exception:
        logger.exception('Attendance could not be worked out from the punches')


async def handle(socket):
    await Connection(socket).run()


def server(host, port):
    return serve(handle, host, port, process_request=door, ping_interval=60, ping_timeout=None, max_size=MAX_MESSAGE)


async def main(host, port):
    async with server(host, port):
        logger.info('Attendance device server is listening on port %s', port)
        while True:
            await apply(recheck=True)
            await asyncio.sleep(TALK_EVERY)
