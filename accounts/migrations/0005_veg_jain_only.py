from django.db import migrations, models


def clear_removed_choices(apps, schema_editor):
    """Old answers that are no longer offered are cleared, so those people pick again."""
    User = apps.get_model('accounts', 'CustomUser')
    User.objects.exclude(food_preference__in=['', 'veg', 'jain']).update(food_preference='')


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0004_food_preferences'),
    ]

    operations = [
        migrations.RunPython(clear_removed_choices, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='customuser',
            name='food_preference',
            field=models.CharField(blank=True, choices=[('veg', 'Veg'), ('jain', 'Jain'), ('none', 'No food')], max_length=10),
        ),
    ]
