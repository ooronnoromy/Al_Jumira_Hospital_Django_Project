from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [('hospital', '0017_pathology_print_settings')]
    operations = [migrations.CreateModel(
        name='Certificate',
        fields=[
            ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('document_type', models.CharField(max_length=16, choices=[('birth', 'Birth Certificate'), ('fitness', 'Fitness Certificate'), ('medical', 'Medical Certificate'), ('referral', 'Referral Letter')])),
            ('patient_name', models.CharField(max_length=200)),
            ('issued_date', models.DateField()),
            ('details', models.JSONField(default=dict)),
            ('created_by', models.CharField(max_length=200)),
            ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
        ],
        options={'db_table': 'hospital_certificates', 'ordering': ['-id']},
    )]
