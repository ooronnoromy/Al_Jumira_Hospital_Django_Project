"""Fail a release build when a hospital template names an unavailable static file."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management.base import BaseCommand, CommandError


REFERENCE = re.compile(r"url_for\(\s*['\"]static['\"]\s*,\s*filename\s*=\s*['\"]([^'\"]+)['\"]")


class Command(BaseCommand):
    help = 'Verify literal hospital template assets exist in the collected static manifest and storage.'

    def handle(self, *args, **options):
        references = {}
        for template in sorted((Path(settings.BASE_DIR) / 'templates').rglob('*.html')):
            for filename in REFERENCE.findall(template.read_text(encoding='utf-8')):
                references.setdefault(filename, set()).add(template.name)
        errors = []
        for filename, templates in sorted(references.items()):
            try:
                staticfiles_storage.url(filename)
                stored_name = staticfiles_storage.stored_name(filename) if hasattr(staticfiles_storage, 'stored_name') else filename
                if not staticfiles_storage.exists(stored_name):
                    raise ValueError('File is absent from collected static storage')
            except (ValueError, OSError) as exc:
                errors.append(f'{filename} ({", ".join(sorted(templates))}): {exc}')
        if errors:
            raise CommandError('Static asset verification failed:\n' + '\n'.join(errors))
        self.stdout.write(self.style.SUCCESS(f'Verified {len(references)} hospital template assets in collected static storage.'))
