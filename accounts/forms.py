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


class LoginForm(forms.Form):
    username = forms.CharField(max_length=255)
    password = forms.CharField(widget=forms.PasswordInput)


class PasswordResetEmailForm(forms.Form):
    # No existence check here: telling visitors "no user found" would reveal
    # which emails have accounts.
    email = forms.EmailField(label="Email Address", max_length=255)


class EditProfileForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['username', 'email', 'profile_picture', 'bio', 'date_of_birth', 'pseudoname', 'address']
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 3, 'cols': 30}),
        } 

