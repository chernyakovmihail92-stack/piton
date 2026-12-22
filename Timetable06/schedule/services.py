from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from .models import User, Lesson, Move, Notice, Event, SLOTS


def allow(condition):
    if not condition:
        raise PermissionDenied


def check(condition, text):
    if not condition:
        raise ValidationError(text)


def snapshot(obj):
    data = {}
    for field in obj._meta.fields:
        value = getattr(obj, field.name)
        if field.choices:
            value = getattr(obj, f'get_{field.name}_display')()
        data[str(field.verbose_name)] = str(value)
    return data


def log(actor, obj, action, before=None, deleted=False):
    Event.objects.create(actor=actor, subject=f'{obj._meta.verbose_name} #{obj.pk} · {obj}',
                         action=action, before=before or {}, after={} if deleted else snapshot(obj))


def announce(lesson, text):
    people = User.objects.filter(Q(group=lesson.group) | Q(favorites=lesson.group) |
                                 Q(pk=lesson.teacher_id), is_active=True).distinct()
    Notice.objects.bulk_create([Notice(recipient=u, message=f'{text} · {lesson} · '
        f'{lesson.get_slot_display()} · ауд. {lesson.room}') for u in people])


def check_position(lesson, target):
    check(target.date.weekday()!=6 and target.slot in dict(SLOTS), 'Выберите учебный день и время.')
    check(lesson.teacher.teacher and lesson.teacher.is_active, 'Преподаватель недоступен.')
    check(target.room.capacity >= lesson.group.size, 'В аудитории недостаточно мест для группы.')
    scheduled = Lesson.objects.filter(status='live', date=target.date, slot=target.slot).exclude(pk=lesson.pk)
    for field, value, message in [('group', lesson.group, 'У группы уже есть занятие.'),
                                  ('teacher',lesson.teacher,'Преподаватель уже ведёт занятие.'),
                                  ('room',target.room,'Аудитория занята.')]:
        check(not scheduled.filter(**{field:value}).exists(), message)


@transaction.atomic
def transition(user, pk, action):
    allow(user.planner)
    obj = get_object_or_404(Lesson.objects.select_for_update(), pk=pk)
    before = snapshot(obj)
    if action == 'delete':
        check(obj.status=='draft', 'Удалять можно только черновики.')
        log(user,obj,'Удаление черновика',before,True)
        obj.delete()
        return
    if action == 'publish':
        check(obj.status=='draft', 'Выберите черновик.')
        check_position(obj,obj)
        obj.status = 'live'
    elif action == 'cancel':
        check(obj.status=='live', 'Занятие уже не проводится.')
        check(not obj.moves.filter(status='new').exists(), 'Сначала рассмотрите заявку на перенос.')
        obj.status = 'cancel'
    else:
        raise PermissionDenied
    obj.save(update_fields=['status'])
    log(user,obj,obj.get_status_display(),before)
    announce(obj,obj.get_status_display())


@transaction.atomic
def propose(user, obj):
    lesson = Lesson.objects.select_for_update().get(pk=obj.lesson_id)
    allow(user.teacher and user.pk==lesson.teacher_id)
    check(lesson.status=='live','Перенос доступен только для опубликованных занятий.')
    check(not lesson.moves.filter(status='new').exists(), 'Заявка уже подана.')
    check((lesson.date,lesson.slot,lesson.room_id)!=(obj.date,obj.slot,obj.room_id),
          'Измените дату, время или аудиторию.')
    check(len(obj.reason.strip())>=5,'Укажите причину от 5 символов.')
    check_position(lesson,obj)
    obj.author = user
    obj.save()
    log(user,obj,'Заявка на перенос')
    for planner in User.objects.filter(Q(role='planner') | Q(is_superuser=True),is_active=True):
        Notice.objects.create(recipient=planner,message=f'Новая заявка на перенос · {lesson}')


@transaction.atomic
def resolve(user, pk, action, comment=''):
    req = get_object_or_404(Move.objects.select_for_update(), pk=pk)
    allow(user.planner if action in ('approve','reject') else
          action=='withdraw' and user.pk==req.author_id)
    check(req.status=='new','Заявка уже рассмотрена.')
    lesson = Lesson.objects.select_for_update().get(pk=req.lesson_id)
    old = snapshot(req)
    if action=='approve':
        check(lesson.status=='live','Занятие не опубликовано.')
        check_position(lesson,req)
        before = snapshot(lesson)
        origin = f'{lesson.date:%d.%m} {lesson.get_slot_display()} (ауд. {lesson.room})'
        lesson.date, lesson.slot, lesson.room = req.date, req.slot, req.room
        lesson.save()
        log(user,lesson,'Перенос занятия',before)
        announce(lesson,f'Перенесено с {origin}')
        req.status='approved'
    elif action=='reject':
        check(5<=len(comment.strip())<=240,'Укажите причину отказа от 5 до 240 символов.')
        req.status,req.reply='rejected',comment.strip()
        Notice.objects.create(recipient=req.author,message=f'{req} отклонён. {req.reply}')
    else:
        req.status='withdrawn'
    req.save()
    log(user,req,req.get_status_display(),old)