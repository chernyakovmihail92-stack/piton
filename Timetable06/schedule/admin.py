from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import ValidationError
from django.forms import ModelForm
from .models import User, Lesson, Room, Subject, Group, Event, Move, Notice


@admin.register(User)
class AccountAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('Расписание',{'fields':('role','group','avatar')}),)
    add_fieldsets = UserAdmin.add_fieldsets + (('Расписание',{'fields':('role','group','first_name','last_name')}),)
    list_display = ['username','last_name','role','group','is_active']
    list_filter = ['role','group','is_active']

    def get_readonly_fields(self,request,obj=None):
        if obj and obj.lessons.filter(status='live').exists():
            return ('role','is_active')
        return ()


class RoomForm(ModelForm):
    def clean_capacity(self):
        value=self.cleaned_data['capacity']
        if self.instance.pk and Lesson.objects.filter(room=self.instance,status='live',group__size__gt=value).exists():
            raise ValidationError('В расписании есть группа большей численности.')
        return value


class GroupForm(ModelForm):
    def clean_size(self):
        value=self.cleaned_data['size']
        if self.instance.pk and Lesson.objects.filter(group=self.instance,status='live',room__capacity__lt=value).exists():
            raise ValidationError('В расписании есть аудитория меньшей вместимости.')
        return value


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    form=RoomForm
    list_display=['name','capacity']


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    form=GroupForm
    list_display=['name','size']


admin.site.register(Subject)


class HistoryAdmin(admin.ModelAdmin):
    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Lesson)
class LessonAdmin(HistoryAdmin):
    list_display=['date','slot','subject','teacher','group','room','status']
    list_filter=['status','group','teacher']
    search_fields=['subject__name','group__name']


admin.site.register([Move,Notice,Event],HistoryAdmin)