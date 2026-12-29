"""Run the hospital LAN server on Windows and keep every part of it running.

Started at boot by the scheduled task that setup.ps1 creates. See docs/LAN_SERVER.md.
"""
import argparse
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
MAX_LOG_BYTES = 10 * 1024 * 1024
MAX_WAIT = 60


def end_children_with_this_process():
    """Put this process in a job object: when it ends for any reason, Windows ends its children too."""
    class Basic(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                    ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                    ('SchedulingClass', wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [('Basic', Basic), ('IoInfo', ctypes.c_uint64 * 6), ('ProcessMemoryLimit', ctypes.c_size_t),
                    ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                    ('PeakJobMemoryUsed', ctypes.c_size_t)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    limits = Extended()
    limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        raise ctypes.WinError(ctypes.get_last_error())
    return job  # stays open until this process ends


class Part:
    def __init__(self, name, command, env, logs):
        self.name, self.command, self.env = name, command, env
        self.log = logs / f'{name}.log'
        self.process, self.started, self.wait, self.next_start = None, 0, 2, 0

    def start(self):
        if self.log.exists() and self.log.stat().st_size > MAX_LOG_BYTES:
            self.log.replace(self.log.with_suffix('.old.log'))
        with self.log.open('ab') as output:
            self.process = subprocess.Popen(
                self.command, cwd=PROJECT, env=self.env, stdin=subprocess.DEVNULL, stdout=output,
                stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        self.started = time.monotonic()

    def keep_running(self, say):
        now = time.monotonic()
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                return
            self.wait = 2 if now - self.started > 300 else min(self.wait * 2, MAX_WAIT)
            say(f'{self.name} stopped (code {code}); starting again in {self.wait}s. See {self.log.name}')
            self.process, self.next_start = None, now + self.wait
        elif now >= self.next_start:
            self.start()
            say(f'{self.name} started')


def parts(data):
    env_file = data / 'lan.env'
    values = dotenv_values(env_file)
    host, web_port = values['HMS_HOST'], values.get('HMS_WEB_PORT') or '8010'
    env = {**os.environ, 'HMS_ENV_FILE': str(env_file), 'PYTHONUNBUFFERED': '1', 'PYTHONUTF8': '1'}
    caddy_env = {**os.environ, 'HMS_HOST': host, 'HMS_WEB_PORT': web_port,
                 'HMS_HTTP_PORT': values.get('HMS_HTTP_PORT') or '80',
                 'HMS_HTTPS_PORT': values.get('HMS_HTTPS_PORT') or '443',
                 'HMS_CADDY_DATA': (data / 'caddy').as_posix()}
    logs = data / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    python = sys.executable
    return logs, [
        # Only Caddy on this computer reaches Waitress; it supplies the visitor's address and https.
        Part('web', [python, '-m', 'waitress', f'--listen=127.0.0.1:{web_port}', '--threads=16',
                     '--trusted-proxy=127.0.0.1', '--trusted-proxy-headers=x-forwarded-for x-forwarded-proto',
                     'pulse_hms.wsgi:application'], env, logs),
        Part('https', [str(data / 'bin' / 'caddy.exe'), 'run', '--config', str(HERE / 'Caddyfile'),
                       '--adapter', 'caddyfile'], caddy_env, logs),
        Part('devices', [python, 'manage.py', 'device_server', '--port', values.get('HMS_DEVICE_PORT') or '8765'],
             env, logs),
        Part('email', [python, 'manage.py', 'send_notification_emails', '--loop'], env, logs),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True, help='Folder with lan.env, bin, caddy and logs.')
    data = parser.parse_args().data.resolve()
    logs, running = parts(data)

    def say(message):
        with (logs / 'server.log').open('a', encoding='utf-8') as output:
            output.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {message}\n')

    job = end_children_with_this_process()
    say(f'LAN server starting (job {job})')
    while True:
        for part in running:
            try:
                part.keep_running(say)
            except OSError as error:
                say(f'{part.name} could not start: {error}')
                part.next_start = time.monotonic() + MAX_WAIT
        time.sleep(1)


if __name__ == '__main__':
    main()
