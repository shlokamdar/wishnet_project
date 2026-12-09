from django.contrib.auth.models import AbstractUser
from django.db import models

class CustomUser(AbstractUser):
    FOOD_CHOICES = [
        ('veg', 'Vegetarian'),
        ('nonveg', 'Non-vegetarian'),
        ('egg', 'Eggetarian'),
        ('vegan', 'Vegan'),
        ('jain', 'Jain'),
        ('any', 'No preference'),
    ]

    email = models.EmailField(unique=True)
    bio = models.TextField(blank=True, null=True)
    profile_picture = models.ImageField(upload_to='profile_pics/', blank=True, null=True)
    is_admin = models.BooleanField(default=False)
    date_of_birth = models.DateField(null=True, blank=True)
    pseudoname = models.CharField(max_length=100, blank=True, null=True)
    address = models.CharField(max_length=100, blank=True, null=True)
    food_preference = models.CharField(max_length=10, choices=FOOD_CHOICES, blank=True)
    food_notes = models.CharField(
        max_length=200, blank=True,
        help_text="Allergies or anything else, e.g. no nuts, no mushrooms.",
    )

    @property
    def display_name(self):
        return self.first_name or self.username

    def __str__(self):
        return self.display_name
