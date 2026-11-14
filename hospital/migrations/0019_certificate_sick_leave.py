from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('hospital', '0018_certificate')]

    operations = [
        migrations.AlterField(
            model_name='certificate',
            name='document_type',
            field=models.CharField(max_length=16, choices=[
                ('birth', 'Birth Certificate'),
                ('fitness', 'Medical Fitness Certificate'),
                ('sick_leave', 'Sick Leave Certificate'),
                ('medical', 'Medical Certificate'),
                ('referral', 'Referral Letter'),
            ]),
        ),
    ]
