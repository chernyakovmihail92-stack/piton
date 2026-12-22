import re
from datetime import date,timedelta
from django.core.paginator import Paginator
from django.db.models import Count, Q, F, Sum
from django.utils import timezone
from .models import Lesson, User, SLOTS


def paginate(request,rows):
    return Paginator(rows,12).get_page(request.GET.get('page'))


def monday(request):
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get('date',''))
        if day.year<2000 or day.year>2099:
            day=today
    except ValueError:
        day=today
    return day-timedelta(days=day.weekday())


def lessons():
    return Lesson.objects.select_related('group','room','subject','teacher')


def for_week(start):
    return lessons().filter(status='live', date__range=(start,start+timedelta(days=5)))


def filter_rows(rows,data):
    for key in ('group','teacher','subject','room'):
        if data.get(key):
            rows=rows.filter(**{key:data[key]})
    if data.get('q'):
        term='(?i)'+re.escape(data['q'])
        rows=rows.filter(Q(subject__name__regex=term)|Q(group__name__regex=term)|
                         Q(teacher__last_name__regex=term)|Q(room__name__regex=term)|Q(note__regex=term))
    return rows


def grid(rows,days):
    cells={}
    for lesson in rows:
        cells.setdefault((lesson.date,lesson.slot),[]).append(lesson)
    return [(number, time.split('–'), [cells.get((day,number),[]) for day in days]) for number,time in SLOTS]


def stats(start):
    rows=for_week(start)
    totals=rows.aggregate(n=Count('pk'), groups=Count('group',distinct=True), teachers=Count('teacher',distinct=True),
                          spare=Sum(F('room__capacity')-F('group__size'),default=0))
    teachers=rows.values('teacher__last_name','teacher__first_name','teacher_id').annotate(
        n=Count('id'),groups=Count('group',distinct=True),
        labs=Count('pk',filter=Q(kind='lab'))).order_by('-n','teacher__last_name')
    return {'totals':totals,'teachers':teachers,
            'rooms':rows.values('room__name').annotate(n=Count('pk')).order_by('-n','room__name')}