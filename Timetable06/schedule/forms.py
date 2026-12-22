from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from .models import User, Lesson, Move, Group, Room, Subject
from .services import check_position


class Signup(UserCreationForm):
    class Meta:
        model = User
        fields = ['username','first_name','last_name','group']

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['group'].required = True


class Profile(forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name','last_name','email','avatar','group']

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.instance.teacher or self.instance.planner:
            del self.fields['group']
        else:
            self.fields['group'].required=True

    def clean_avatar(self):
        image = self.cleaned_data.get('avatar')
        if image and 'avatar' in self.files:
            if image.size > 2*1024*1024 or image.image.format not in ('JPEG','WEBP','PNG'):
                raise ValidationError('Принимаются PNG, JPEG или WebP до 2 МБ.')
        return image


class CalendarInput(forms.DateInput):
    input_type = 'date'

    def __init__(self):
        super().__init__(format='%Y-%m-%d',attrs={'min':'2000-01-01','max':'2099-12-31'})


class PositionForm(forms.ModelForm):
    def clean_date(self):
        value = self.cleaned_data['date']
        if not 2000 <= value.year <= 2099:
            raise ValidationError('Год должен быть от 2000 до 2099.')
        return value


class LessonForm(PositionForm):
    class Meta:
        model = Lesson
        fields = ['subject','kind','group','teacher','date','slot','room','note']
        widgets = {'date':CalendarInput()}

    def clean(self):
        data = super().clean()
        if all(data.get(k) for k in ('group','teacher','date','slot','room')):
            lesson = Lesson(**data)
            lesson.pk = self.instance.pk
            check_position(lesson,lesson)
        return data


class MoveForm(PositionForm):
    class Meta:
        model = Move
        fields = ['date','slot','room','reason']
        widgets = {'date':CalendarInput(),'reason':forms.Textarea(attrs={'rows':3})}


class Filters(forms.Form):
    group = forms.ModelChoiceField(Group.objects.all(), required=False, empty_label='Все группы',label='Группа')
    teacher = forms.ModelChoiceField(User.objects.filter(role='teacher',is_active=True).order_by('last_name'),
        required=False,empty_label='Все преподаватели',label='Преподаватель')
    room = forms.ModelChoiceField(Room.objects.all(), required=False, empty_label='Все аудитории',label='Аудитория')
    subject = forms.ModelChoiceField(Subject.objects.all(), required=False, empty_label='Все дисциплины',label='Дисциплина')
    q = forms.CharField(required=False,max_length=80,label='Поиск',
                        widget=forms.TextInput(attrs={'placeholder':'Поиск по расписанию'}))