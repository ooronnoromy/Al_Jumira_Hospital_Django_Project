from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('care', '0006_appointmentdetail_blood_group')]

    operations = [
        migrations.AddField(
            model_name='appointmentdetail',
            name='gender',
            field=models.CharField(
                blank=True, db_default='', default='', max_length=16,
                choices=[('female', 'Female'), ('male', 'Male'), ('other', 'Other'),
                         ('undisclosed', 'Prefer not to say')],
            ),
        ),
    ]
