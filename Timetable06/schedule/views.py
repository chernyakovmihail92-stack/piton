import csv
import re
from datetime import timedelta
from functools import wraps
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import services as ops
from .models import User, Group, Room, Subject, Lesson, Move, Event
from .forms import Signup, Profile, LessonForm, MoveForm, Filters
from .selectors import monday, for_week, filter_rows, grid, lessons, stats, paginate


def form_page(request,form,title):
    return render(request,'form.html',{'form':form,'title':title})


def action(func):
    @wraps(func)
    def wrapped(request,*args,**kwargs):
        try:
            with transaction.atomic():
                return func(request,*args,**kwargs)
        except ValidationError as error:
            messages.error(request,' '.join(error.messages))
        except IntegrityError:
            messages.error(request,'Расписание изменилось. Проверьте занятость и повторите действие.')
        return redirect('dashboard')
    return login_required(wrapped)


def signup(request):
    form=Signup(request.POST or None)
    if request.method=='POST' and form.is_valid():
        login(request,form.save())
        return redirect('dashboard')
    return form_page(request,form,'Регистрация студента')


@login_required
def profile(request):
    form=Profile(request.POST or None, request.FILES or None,instance=request.user)
    if request.method=='POST' and form.is_valid():
        form.save()
        return redirect('dashboard')
    return form_page(request,form,'Мой профиль')


def week(request):
    start=monday(request)
    days=[start+timedelta(days=i) for i in range(6)]
    data=request.GET.copy()
    user=request.user
    if not any(k in data for k in Filters.base_fields):
        if user.is_authenticated and user.teacher:
            data['teacher']=str(user.pk)
        else:
            group=user.group if user.is_authenticated else None
            group=group or Group.objects.first()
            if group:
                data['group']=str(group.pk)
    form=Filters(data)
    valid=form.is_valid()
    rows=filter_rows(for_week(start),form.cleaned_data) if valid else lessons().none()
    listing=request.GET.get('view')=='list'
    ctx={'form':form,'today':timezone.localdate(),'days':days,'start':start,'end':days[-1],
         'prev':start-timedelta(days=7),'next':start+timedelta(days=7),'listing':listing,
         'page':paginate(request,rows) if listing else None,'grid':[] if listing else grid(rows,days),
         'count':rows.count(), 'group':form.cleaned_data.get('group')}
    if valid and not ctx['count']:
        match = filter_rows(lessons().filter(status='live'), form.cleaned_data).order_by('-date').first()
        ctx['last_match'] = match.date if match else None
    if ctx['group'] and user.is_authenticated:
        ctx['subscribed']=user.favorites.filter(pk=ctx['group'].pk).exists()
    return render(request,'week.html',ctx)


def detail(request,pk):
    lesson=get_object_or_404(lessons(),pk=pk)
    if lesson.status!='live' and not (request.user.is_authenticated and request.user.planner):
        raise Http404
    return render(request,'detail.html',{'lesson':lesson,'pending':lesson.moves.filter(status='new').exists()})


def directory(request,kind):
    sets={'groups':('Группы',Group.objects.all(),'group','name'),
          'rooms':('Аудитории',Room.objects.all(),'room','name'),
          'subjects':('Дисциплины',Subject.objects.all(),'subject','name'),
          'teachers':('Преподаватели',User.objects.filter(role='teacher',is_active=True).order_by('last_name'),'teacher','last_name')}
    if kind not in sets:
        raise Http404
    title,rows,key,field=sets[kind]
    q=request.GET.get('q','').strip()[:80]
    if q:
        pattern='(?i)'+re.escape(q)
        condition=Q(**{field+'__regex':pattern})
        if key=='teacher':
            condition |= Q(first_name__regex=pattern)
        rows=rows.filter(condition)
    return render(request,'directory.html',{'title':title,'key':key,'page':paginate(request,rows),'q':q})


@login_required
def dashboard(request):
    user=request.user
    rows=lessons()
    if user.planner:
        rows=rows.order_by('-pk')
        if request.GET.get('status'):
            rows=rows.filter(status=request.GET['status'])
    else:
        rows=rows.filter(status='live',date__gte=timezone.localdate())
        rows=rows.filter(teacher=user) if user.teacher else rows.filter(group=user.group)
    return render(request,'dashboard.html',{'page':paginate(request,rows),'statuses':Lesson.Status.choices})


@action
def edit(request,pk=None):
    ops.allow(request.user.planner)
    obj=get_object_or_404(Lesson.objects.select_for_update(),pk=pk) if pk else Lesson()
    ops.check(obj.status=='draft','Редактирование доступно для черновиков.')
    before=ops.snapshot(obj) if pk else {}
    form=LessonForm(request.POST or None,instance=obj,initial={} if pk else {'date':timezone.localdate()})
    if request.method=='POST' and form.is_valid():
        obj=form.save()
        ops.log(request.user,obj,'Редактирование' if pk else 'Новый черновик',before)
        return redirect('detail',pk=obj.pk)
    return form_page(request,form,'Редактирование занятия' if pk else 'Новое занятие')


@require_POST
@action
def transition(request,pk,command):
    ops.transition(request.user,pk,command)
    messages.success(request,'Расписание обновлено.')
    return redirect('dashboard')


@action
def propose(request,pk):
    obj=get_object_or_404(lessons(),pk=pk,teacher=request.user,status='live')
    ops.allow(request.user.teacher)
    form=MoveForm(request.POST or None,initial={'date':obj.date,'slot':obj.slot,'room':obj.room})
    if request.method=='POST' and form.is_valid():
        req=form.save(commit=False)
        req.lesson=obj
        try:
            ops.propose(request.user,req)
        except ValidationError as exc:
            form.add_error(None,exc)
        else:
            messages.success(request,'Заявка отправлена диспетчеру.')
            return redirect('moves')
    return form_page(request,form,f'Перенос · {obj}')


@login_required
def moves(request):
    user=request.user
    ops.allow(user.planner or user.teacher)
    rows=Move.objects.select_related('author','room','lesson__group','lesson__subject','lesson__room')
    if not user.planner:
        rows=rows.filter(author=user)
    return render(request,'moves.html',{'page':paginate(request,rows)})


@require_POST
@action
def resolve(request,pk,command):
    ops.resolve(request.user,pk,command,request.POST.get('reply',''))
    messages.success(request,'Статус заявки обновлён.')
    return redirect('moves')


@require_POST
@login_required
def subscribe(request,pk):
    group=get_object_or_404(Group,pk=pk)
    favorites=request.user.favorites
    if favorites.filter(pk=pk).exists():
        favorites.remove(group)
    else:
        favorites.add(group)
    return redirect('/?group='+str(pk))


@login_required
def notices(request):
    if request.method=='POST':
        request.user.notices.update(read=True)
        return redirect('notices')
    return render(request,'notices.html',{'page':paginate(request,request.user.notices.all())})


@login_required
def journal(request,pk=None):
    ops.allow(request.user.planner)
    if pk:
        return render(request,'event.html',{'event':get_object_or_404(Event,pk=pk)})
    return render(request,'journal.html',{'page':paginate(request,Event.objects.select_related('actor'))})


@login_required
def statistics(request,export=False):
    ops.allow(request.user.planner)
    start=monday(request)
    ctx=stats(start)
    if not export:
        ctx.update(start=start,prev=start-timedelta(days=7),next=start+timedelta(days=7))
        return render(request,'stats.html',ctx)
    response=HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition']='attachment; filename="week.csv"'
    response.write('\ufeff')
    writer=csv.writer(response,delimiter=';')
    writer.writerow(['Преподаватель','Пар','Групп','Лабораторных'])
    for row in ctx['teachers']:
        name=(row['teacher__last_name']+' '+row['teacher__first_name']).strip()
        writer.writerow([name if name[:1].isalnum() else "'"+name,row['n'],row['groups'],row['labs']])
    return response
