from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('dramas', '0002_userdrama'),
    ]

    operations = [
        migrations.AddField(
            model_name='drama',
            name='poster_image',
            field=models.ImageField(
                blank=True,
                null=True,
                upload_to='dramas/posters/',
            ),
        ),
        migrations.AddField(
            model_name='drama',
            name='is_manual',
            field=models.BooleanField(default=False),
        ),
    ]
