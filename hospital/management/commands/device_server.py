"""Keep receiving punches from attendance devices (Administration > Attendance Devices)."""
import asyncio
import os

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Run the WebSocket server that attendance devices connect to.'

    def add_arguments(self, parser):
        parser.add_argument('--host', default='0.0.0.0')
        parser.add_argument('--port', type=int, default=int(os.getenv('PORT') or 8765))

    def handle(self, *args, **options):
        from hospital.device_server import main
        self.stdout.write(f'Waiting for attendance devices on port {options["port"]}. Press Ctrl+C to stop.')
        self.stdout.flush()
        try:
            asyncio.run(main(options['host'], options['port']))
        except KeyboardInterrupt:
            pass
