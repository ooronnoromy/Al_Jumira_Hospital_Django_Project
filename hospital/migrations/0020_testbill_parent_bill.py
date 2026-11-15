from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('hospital', '0019_certificate_sick_leave')]
    operations = [
        migrations.AddField(
            model_name='testbill', name='parent_bill',
            field=models.ForeignKey(blank=True, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='additional_bills', to='hospital.testbill'),
        ),
    ]
