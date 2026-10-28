from django.contrib.staticfiles.apps import StaticFilesConfig


class HospitalStaticFilesConfig(StaticFilesConfig):
    # Tailwind build inputs import npm packages and aren't browser assets.
    ignore_patterns = [*StaticFilesConfig.ignore_patterns, 'src']
