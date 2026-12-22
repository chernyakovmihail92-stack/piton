from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class Group(models.Model):
    name = models.CharField('Группа', max_length=24, unique=True)
    size = models.PositiveSmallIntegerField('Численность', validators=[MinValueValidator(1)])

    class Meta:
        ordering = ['name']
        verbose_name = 'группа'
        verbose_name_plural = 'Группы'

    def __str__(self):
        return self.name


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = 'student', 'Студент'
        TEACHER = 'teacher', 'Преподаватель'
        PLANNER = 'planner', 'Диспетчер'

    role = models.CharField('Роль', max_length=12, choices=Role, default=Role.STUDENT)
    group = models.ForeignKey(Group, models.PROTECT, blank=True, null=True, verbose_name='Группа')
    avatar = models.ImageField('Фотография', upload_to='avatars/', blank=True)
    favorites = models.ManyToManyField(Group, blank=True, related_name='subscribers', verbose_name='Избранные группы')

    @property
    def planner(self):
        return self.is_superuser or self.role == self.Role.PLANNER

    @property
    def teacher(self):
        return not self.planner and self.role == self.Role.TEACHER

    @property
    def short(self):
        return f'{self.last_name} {self.first_name[:1]}.' if self.last_name and self.first_name else str(self)

    def __str__(self):
        return self.get_full_name() or self.username


class Subject(models.Model):
    name = models.CharField('Дисциплина', max_length=100, unique=True)
    description = models.TextField('Описание', blank=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'дисциплина'
        verbose_name_plural = 'Дисциплины'

    def __str__(self):
        return self.name


class Room(models.Model):
    name = models.CharField('Аудитория', max_length=32, unique=True)
    capacity = models.PositiveSmallIntegerField('Вместимость', validators=[MinValueValidator(1)])

    class Meta:
        ordering = ['name']
        verbose_name = 'аудитория'
        verbose_name_plural = 'Аудитории'

    def __str__(self):
        return self.name


SLOTS = [(1,'08:30–10:00'), (2,'10:10–11:40'), (3,'12:10–13:40'),
         (4,'13:50–15:20'), (5,'15:30–17:00'), (6,'17:10–18:40')]


class Position(models.Model):
    date = models.DateField('Дата')
    slot = models.PositiveSmallIntegerField('Время занятия', choices=SLOTS)
    room = models.ForeignKey(Room, models.PROTECT, verbose_name='Аудитория')

    class Meta:
        abstract = True

    def clean(self):
        if self.date and self.date.weekday() == 6:
            raise ValidationError('Воскресенье — выходной. Выберите другой день.')


class Lesson(Position):
    class Kind(models.TextChoices):
        LECTURE = 'lecture', 'Лекция'
        PRACTICE = 'practice', 'Практика'
        LAB = 'lab', 'Лабораторная'
        SEMINAR = 'seminar', 'Семинар'

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Черновик'
        LIVE = 'live', 'Опубликовано'
        CANCEL = 'cancel', 'Отменено'

    group = models.ForeignKey(Group, models.PROTECT, verbose_name='Группа')
    teacher = models.ForeignKey(User, models.PROTECT, limit_choices_to={'role':'teacher','is_active':True},
                                related_name='lessons', verbose_name='Преподаватель')
    subject = models.ForeignKey(Subject, models.PROTECT, verbose_name='Дисциплина')
    kind = models.CharField('Вид занятия', max_length=12, choices=Kind)
    status = models.CharField('Статус', max_length=10, choices=Status, default=Status.DRAFT)
    note = models.CharField('Примечание', max_length=250, blank=True)

    class Meta:
        ordering = ['date','slot','group__name','id']
        verbose_name = 'занятие'
        verbose_name_plural = 'Занятия'
        constraints = [
            models.UniqueConstraint(fields=['date','slot',key], condition=Q(status='live'),
                                    name='unique_live_'+key) for key in ('room','group','teacher')
        ] + [models.CheckConstraint(condition=Q(slot__range=(1,6)), name='valid_slot')]

    def __str__(self):
        return f'{self.group} · {self.subject} · {self.date:%d.%m.%Y}'


class Move(Position):
    class Status(models.TextChoices):
        NEW = 'new', 'На рассмотрении'
        APPROVED = 'approved', 'Согласован'
        REJECTED = 'rejected', 'Отклонён'
        WITHDRAWN = 'withdrawn', 'Отозван'

    lesson = models.ForeignKey(Lesson, models.PROTECT, related_name='moves', verbose_name='Занятие')
    author = models.ForeignKey(User, models.PROTECT, verbose_name='Инициатор')
    reason = models.CharField('Причина переноса', max_length=240)
    reply = models.CharField('Ответ диспетчера', max_length=240, blank=True)
    status = models.CharField('Статус', max_length=12, choices=Status, default=Status.NEW)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-pk']
        verbose_name = 'перенос'
        verbose_name_plural = 'Заявки на перенос'
        constraints = [models.UniqueConstraint(fields=['lesson'], condition=Q(status='new'), name='one_request')]

    def __str__(self):
        return f'Перенос №{self.pk} · {self.lesson.subject}'


class Notice(models.Model):
    recipient = models.ForeignKey(User, models.CASCADE, related_name='notices', verbose_name='Получатель')
    message = models.TextField('Текст')
    read = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-pk']
        verbose_name = 'уведомление'
        verbose_name_plural = 'Уведомления'

    def __str__(self):
        return self.message


class Event(models.Model):
    actor = models.ForeignKey(User, models.PROTECT, verbose_name='Пользователь')
    subject = models.CharField('Объект', max_length=250)
    action = models.CharField('Операция', max_length=120)
    before = models.JSONField('До', default=dict)
    after = models.JSONField('После', default=dict)
    created = models.DateTimeField('Дата',auto_now_add=True)

    class Meta:
        ordering = ['-pk']
        verbose_name = 'операция'
        verbose_name_plural = 'Журнал операций'

    def __str__(self):
        return self.action