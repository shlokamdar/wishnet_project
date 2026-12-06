from django import forms

from .models import Wishlist, WishlistItem


class WishlistForm(forms.ModelForm):
    class Meta:
        model = Wishlist
        fields = ['title', 'description', 'category']
        labels = {'title': 'Name your list', 'description': 'A note (optional)', 'category': 'Category'}
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'My birthday wishes'}),
            'description': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Sizes, favourite colours, things I already have…'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')


class WishlistItemForm(forms.ModelForm):
    class Meta:
        model = WishlistItem
        fields = ['name', 'url', 'price_range', 'description', 'image']
        labels = {
            'name': 'I would love…', 'url': 'Link (optional)', 'price_range': 'Price range (optional)',
            'description': 'Details (optional)', 'image': 'Photo (optional)',
        }
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'A cosy knitted blanket'}),
            'url': forms.URLInput(attrs={'placeholder': 'https://…'}),
            'description': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Colour, size, where to buy…'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['price_range'].choices = [('', 'No idea / any')] + list(WishlistItem.RANGE_CHOICES)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')
