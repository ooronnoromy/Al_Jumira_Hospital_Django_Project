from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('care', '0005_appointment_address')]

    operations = [
        migrations.AddField(
            model_name='appointmentdetail',
            name='blood_group',
            field=models.CharField(blank=True, db_default='', default='', max_length=7),
        ),
    ]
