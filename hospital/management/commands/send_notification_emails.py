"""Send the owner's email alerts. Run once from a scheduler, or keep running with --loop."""
import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

logger = logging.getLogger('django')


class Command(BaseCommand):
    help = 'Send new hospital email notifications (Administration > Notification Settings).'

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true', help='Keep running and check again and again.')
        parser.add_argument('--every', type=int, default=300, help='Seconds between checks with --loop (at least 60).')

    def handle(self, *args, **options):
        from hospital.email_notifications import run_check
        if not options['loop']:
            self.stdout.write('Email notifications: ' + run_check())
            return
        previous = None
        while True:
            close_old_connections()
            try:
                result = run_check()
                if result != previous:
                    self.stdout.write('Email notifications: ' + result)
                    self.stdout.flush()
                previous = result
            except Exception:  # keep running after a database restart or similar
                logger.exception('Email notification check failed')
            close_old_connections()
            time.sleep(max(60, options['every']))
