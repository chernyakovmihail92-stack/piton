from django.contrib.auth import views as auth
from django.urls import path
from . import views as v

urlpatterns = [
    path('',v.week,name='week'),
    path('login/',auth.LoginView.as_view(template_name='form.html',extra_context={'title':'Вход'}),name='login'),
    path('logout/',auth.LogoutView.as_view(),name='logout'),
    path('signup/',v.signup,name='signup'),
    path('profile/',v.profile,name='profile'),
    path('cabinet/',v.dashboard,name='dashboard'),
    path('directory/<str:kind>/',v.directory,name='directory'),
    path('groups/<int:pk>/follow/',v.subscribe,name='subscribe'),
    path('notices/',v.notices,name='notices'),
    path('lessons/add/',v.edit,name='add'),
    path('lessons/<int:pk>/',v.detail,name='detail'),
    path('lessons/<int:pk>/edit/',v.edit,name='edit'),
    path('lessons/<int:pk>/move/',v.propose,name='propose'),
    path('lessons/<int:pk>/<str:command>/',v.transition,name='transition'),
    path('moves/',v.moves,name='moves'),
    path('moves/<int:pk>/<str:command>/',v.resolve,name='resolve'),
    path('journal/',v.journal,name='journal'),
    path('journal/<int:pk>/',v.journal,name='event'),
    path('stats/',v.statistics,name='stats'),
    path('stats/week.csv',v.statistics,{'export':True},name='export'),
]