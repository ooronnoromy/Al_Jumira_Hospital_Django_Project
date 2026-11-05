"""Read-only deployment verification of migrations, tables and model columns."""
from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, router
from django.db.migrations.executor import MigrationExecutor


class Command(BaseCommand):
    help = 'Verify migrations, application tables, columns, and PostgreSQL data permissions without changing records.'

    def handle(self, *args, **options):
        executor = MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            raise CommandError('Unapplied migrations exist. Run python manage.py migrate --noinput first.')
        problems = []
        checked = set()
        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names(cursor))
            for model in apps.get_models(include_auto_created=True):
                opts = model._meta
                if not opts.managed or opts.proxy or not router.allow_migrate_model(connection.alias, model):
                    continue
                table = opts.db_table
                if table in checked:
                    continue
                checked.add(table)
                if table not in tables:
                    problems.append(f'Missing table: {table}')
                    continue
                columns = {column.name for column in connection.introspection.get_table_description(cursor, table)}
                for field in opts.local_concrete_fields:
                    if field.column not in columns:
                        problems.append(f'Missing column: {table}.{field.column}')
                if connection.vendor == 'postgresql':
                    for privilege in ('SELECT', 'INSERT', 'UPDATE', 'DELETE'):
                        cursor.execute('SELECT has_table_privilege(current_user, %s, %s)',
                                       [connection.ops.quote_name(table), privilege])
                        if not cursor.fetchone()[0]:
                            problems.append(f'Missing {privilege} permission: {table}')
                    pk = opts.pk
                    if pk and pk.get_internal_type() in ('AutoField', 'BigAutoField', 'SmallAutoField'):
                        cursor.execute('SELECT pg_get_serial_sequence(%s, %s)',
                                       [connection.ops.quote_name(table), pk.column])
                        sequence = cursor.fetchone()[0]
                        if sequence:
                            cursor.execute("SELECT has_sequence_privilege(current_user, %s, 'USAGE')", [sequence])
                            if not cursor.fetchone()[0]:
                                problems.append(f'Missing sequence USAGE permission: {table}')
        if problems:
            raise CommandError('\n'.join(problems))
        self.stdout.write(self.style.SUCCESS(
            f'Verified {len(checked)} tables: migrations, model columns, and database permissions are ready.'))
