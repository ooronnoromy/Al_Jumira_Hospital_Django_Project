"""Apply migrations with an administrator credential kept only in memory."""

from getpass import getpass

from django.core.management import BaseCommand, CommandError, call_command
from django.db import connections


class Command(BaseCommand):
    help = 'Prompt for a PostgreSQL administrator to apply database migrations.'

    def handle(self, *args, **options):
        connection = connections['default']
        if connection.vendor != 'postgresql':
            raise CommandError('This command requires PostgreSQL.')
        self.stdout.write(f"Database: {connection.settings_dict['NAME']}")
        username = input('Migration administrator [postgres]: ').strip() or 'postgres'
        password = getpass('Administrator password: ')
        if not password:
            raise CommandError('An administrator password is required.')
        original = connection.settings_dict.copy()
        connection.close()
        connection.settings_dict.update(USER=username, PASSWORD=password)
        try:
            call_command('migrate', interactive=False, verbosity=options['verbosity'])
        finally:
            connection.close()
            connection.settings_dict.clear()
            connection.settings_dict.update(original)
