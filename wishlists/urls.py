from django.urls import path
from . import views

app_name = 'wishlists'

urlpatterns = [
    path('', views.vault, name='vault'),
    path('<int:pk>/share/toggle/', views.toggle_share, name='toggle_share'),
    path('s/<str:token>/', views.shared_wishlist, name='shared_wishlist'),
    path('create/', views.create_wishlist, name='create_wishlist'),
    path('wishlist_detail/<int:pk>/', views.wishlist_detail, name='wishlist_detail'),
    path('<int:pk>/edit/', views.edit_wishlist, name='edit_wishlist'),
    path('wishlist/<int:wishlist_id>/add-item/', views.add_item, name='add_item'),
    path('item/<int:pk>/edit/', views.edit_item, name='edit_item'),
    path('item/<int:pk>/delete/', views.delete_item, name='delete_item'),
]
