from django import forms
from django.utils import timezone

from .models import Group, Membership, Wish


class GroupForm(forms.ModelForm):
    class Meta:
        model = Group
        fields = ['name', 'budget_limit', 'registration_deadline', 'group_members_limit']
        labels = {
            'name': 'Group name',
            'budget_limit': 'Gift budget (₹)',
            'registration_deadline': 'Sign-up deadline',
            'group_members_limit': 'Maximum members',
        }
        widgets = {
            'registration_deadline': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['registration_deadline'].required = True
        self.fields['budget_limit'].required = True
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')

    def clean_registration_deadline(self):
        deadline = self.cleaned_data['registration_deadline']
        if deadline and deadline <= timezone.now():
            raise forms.ValidationError("Pick a deadline in the future.")
        return deadline

    def clean_group_members_limit(self):
        limit = self.cleaned_data['group_members_limit']
        if limit < 3:
            raise forms.ValidationError("A Secret Santa group needs room for at least 3 people.")
        return limit


class PreferencesForm(forms.ModelForm):
    class Meta:
        model = Membership
        fields = ['preferences']
        labels = {'preferences': 'Gift preferences'}
        widgets = {'preferences': forms.Textarea(attrs={
            'rows': 3, 'class': 'form-control',
            'placeholder': 'e.g. Loves tea and fantasy books. Size M. No chocolate (allergy).',
        })}


class WishForm(forms.ModelForm):
    class Meta:
        model = Wish
        fields = ['text', 'link', 'price']
        labels = {'text': 'I would love…', 'link': 'Link (optional)', 'price': 'Approx. price ₹ (optional)'}
        widgets = {
            'text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'A cosy blanket'}),
            'link': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://…'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'step': 1}),
        }
