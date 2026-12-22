from datetime import timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from schedule.models import Lesson, User, Room, Subject, Group, Move
from schedule import services


class Command(BaseCommand):
    help = 'Создаёт демо-расписание на шесть недель в пустой базе.'

    @transaction.atomic
    def handle(self,*args,**kwargs):
        if any(m.objects.exists() for m in (User,Group,Subject,Room,Lesson)):
            self.stdout.write('В базе уже есть данные. Ничего не изменено.')
            return
        def account(name,role,first,last,group=None):
            return User.objects.create_user(username=name,password='study12345',role=role,
                first_name=first,last_name=last,group=group,is_staff=name=='admin',is_superuser=name=='admin')
        groups=[Group.objects.create(name=name,size=20+i*2) for i,name in enumerate(['ПрИ-201','ПрИ-202','ПрИ-203'])]
        rooms=[Room.objects.create(name=name,capacity=28+i*3) for i,name in enumerate(['201','304','412','105','218','307'])]
        Room.objects.create(name='112',capacity=12)
        planner=account('planner','planner','Мария','Ильина')
        account('admin','planner','Иван','Соколов')
        account('student','student','Кирилл','Иванов',groups[0])
        teachers=[account(login,'teacher',first,last) for login,first,last in [
            ('teacher','Андрей','Сергеев'),('orlov','Денис','Орлов'),('petrova','Анна','Петрова'),
            ('smirnova','Ольга','Смирнова'),('volkov','Максим','Волков'),('lebedeva','Елена','Лебедева')]]
        subjects=[Subject.objects.create(name=s) for s in ['Веб-разработка','Базы данных','Высшая математика',
            'Английский язык','Алгоритмы','Компьютерные сети']]
        plan=[[0,1,None,3,4,None],[2,0,1,None,5,4],[4,2,5,0,None,1],[1,None,3,4,0,None],
              [None,5,2,1,3,None],[None,None,None,None,None,None]]
        today=timezone.localdate()
        start=today-timedelta(days=today.weekday())
        rows=[]
        for w in range(-1,5):
            for d,day in enumerate(plan):
                for i,subject in enumerate(day):
                    if subject is None:
                        continue
                    for g,group in enumerate(groups):
                        s=(subject+g)%6
                        rows.append(Lesson(date=start+timedelta(days=w*7+d),slot=i+1,
                            group=group,teacher=teachers[s],subject=subjects[s],room=rooms[(s+i)%6],
                            kind=['lecture','practice','lab','seminar'][(d+i+g)%4],status='live'))
        Lesson.objects.bulk_create(rows)
        draft=Lesson.objects.create(group=groups[0],teacher=teachers[1],subject=subjects[1],room=rooms[2],
                                  date=start+timedelta(days=5),slot=2,kind='practice')
        services.log(planner,draft,'Создание черновика')
        lesson=Lesson.objects.get(group=groups[0],date=start+timedelta(days=3),slot=5)
        services.propose(teachers[0],Move(lesson=lesson,date=start+timedelta(days=4),slot=6,
                                          room=rooms[1],reason='Нужна аудитория с компьютерами'))
        past=Lesson.objects.get(group=groups[0],date=start-timedelta(days=7),slot=1)
        req=Move(lesson=past,date=past.date,slot=1,room=rooms[4],reason='Замена аудитории')
        services.propose(teachers[0],req)
        services.resolve(planner,req.pk,'approve')
        self.stdout.write(f'Создано занятий: {len(rows)} и один черновик.')