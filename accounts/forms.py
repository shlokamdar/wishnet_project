from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import CustomUser

class CustomUserCreationForm(UserCreationForm):
    """Short sign-up: name, email, password. The email doubles as the username."""

    class Meta:
        model = CustomUser
        fields = ['first_name', 'email']
        labels = {'first_name': 'Your name', 'email': 'Email'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = True
        self.fields['email'].required = True
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if CustomUser.objects.filter(email__iexact=email).exists() or CustomUser.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("This email is already registered. Try logging in instead.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data['email']
        if commit:
            user.save()
        return user


class EditProfileForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['first_name', 'profile_picture', 'bio', 'date_of_birth', 'address']
        labels = {
            'first_name': 'Your name', 'profile_picture': 'Photo', 'bio': 'A little about you',
            'date_of_birth': 'Birthday', 'address': 'Delivery address (only you see this)',
        }
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 3}),
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = True
        for name, field in self.fields.items():
            if name != 'profile_picture':
                field.widget.attrs.setdefault('class', 'form-control')
