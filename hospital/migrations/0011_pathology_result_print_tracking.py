from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('hospital', '0010_staff_user_roles')]

    operations = [
        migrations.AddField('testbillitem', 'result_printed_at', models.TextField(blank=True, null=True)),
        migrations.AddField('testbillitem', 'result_printed_by', models.TextField(blank=True, null=True)),
        migrations.AddField('testbillitem', 'result_print_count', models.PositiveIntegerField(default=0, db_default=0)),
    ]
