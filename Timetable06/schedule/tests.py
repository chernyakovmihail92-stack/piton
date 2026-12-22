from datetime import date,timedelta
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import IntegrityError,transaction
from django.test import TestCase
from django.urls import reverse
from .models import Group,Room,Subject,User,Lesson,Move,Event
from . import services as ops
from .selectors import stats


class TimetableTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.start=date(2026,12,14)
        cls.group=Group.objects.create(name='ПрИ-201',size=21)
        cls.other_group=Group.objects.create(name='ПрИ-202',size=23)
        cls.room=Room.objects.create(name='304',capacity=24)
        cls.second=Room.objects.create(name='305',capacity=30)
        cls.subject=Subject.objects.create(name='Базы данных')
        cls.planner=User.objects.create(username='planner',role='planner')
        cls.teacher=User.objects.create(username='teacher',role='teacher')
        cls.other=User.objects.create(username='other',role='teacher')
        cls.student=User.objects.create(username='student',group=cls.group)
        cls.lesson=Lesson.objects.create(group=cls.group,room=cls.room,teacher=cls.teacher,subject=cls.subject,
                                        date=cls.start,slot=1,kind='lab',status='live')
        cls.fields={'group':cls.group.pk,'room':cls.room.pk,'teacher':cls.teacher.pk,
                    'subject':cls.subject.pk,'date':'2026-12-14','slot':2,'kind':'lab'}

    def proposal(self):
        req=Move(lesson=self.lesson,date=self.start,slot=2,room=self.room,reason='Замена времени')
        ops.propose(self.teacher,req)
        return req

    def test_registration(self):
        self.client.post('/signup/',{'username':'newbie','group':self.group.pk,'password1':'Hello12345t',
            'password2':'Hello12345t','role':'planner'})
        self.assertEqual(User.objects.get(username='newbie').role,'student')

    def test_filters(self):
        args={'date':self.start,'q':'бАзЫ','view':'list','room':self.room.pk,'teacher':self.teacher.pk}
        self.assertContains(self.client.get('/',args),'08:30')
        self.assertNotContains(self.client.get('/',dict(args,room=self.second.pk)),'08:30')

    def test_draft_crud(self):
        self.client.force_login(self.planner)
        self.assertEqual(self.client.post('/lessons/add/',self.fields).status_code,302)
        draft=Lesson.objects.get(status='draft')
        self.client.post(reverse('edit',args=[draft.pk]),dict(self.fields,slot=3))
        draft.refresh_from_db()
        self.assertEqual(draft.slot,3)
        self.assertEqual(self.client.get(reverse('detail',args=[draft.pk])).status_code,200)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('detail',args=[draft.pk])).status_code,404)
        ops.transition(self.planner,draft.pk,'delete')
        self.assertFalse(Lesson.objects.filter(pk=draft.pk).exists())

    def test_publish_cancel(self):
        self.lesson.status='draft'
        self.lesson.save()
        ops.transition(self.planner,self.lesson.pk,'publish')
        ops.transition(self.planner,self.lesson.pk,'cancel')
        self.assertEqual(self.student.notices.count(),2)
        self.assertEqual(stats(self.start)['totals']['n'],0)

    def test_resource_conflicts(self):
        for key in ('teacher','room','group'):
            attrs=dict(group=self.other_group,teacher=self.other,room=self.second,date=self.start,slot=1)
            attrs[key]=getattr(self.lesson,key)
            lesson=Lesson(**attrs)
            with self.assertRaises(ValidationError):
                ops.check_position(lesson,lesson)

    def test_constraint(self):
        with self.assertRaises(IntegrityError),transaction.atomic():
            Lesson.objects.create(group=self.group,teacher=self.other,room=self.second,subject=self.subject,
                                  date=self.start,slot=1,kind='lab',status='live')

    def test_small_room(self):
        room=Room.objects.create(name='101',capacity=10)
        self.client.force_login(self.planner)
        result=self.client.post('/lessons/add/',dict(self.fields,room=room.pk))
        self.assertContains(result,'недостаточно мест')

    def test_sunday(self):
        self.client.force_login(self.planner)
        result=self.client.post('/lessons/add/',dict(self.fields,date=self.start+timedelta(days=6)))
        self.assertContains(result,'Воскресенье')

    def test_request_approval(self):
        self.client.force_login(self.teacher)
        result=self.client.post(reverse('propose',args=[self.lesson.pk]),dict(self.fields,reason='Замена аудитории'))
        self.assertRedirects(result,'/moves/')
        req=Move.objects.get()
        ops.resolve(self.planner,req.pk,'approve')
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.slot,2)
        event=Event.objects.get(action='Перенос занятия')
        self.assertEqual(event.before['Время занятия'],'08:30–10:00')
        self.assertTrue(self.student.notices.exists())
        with self.assertRaises(ValidationError):
            ops.resolve(self.planner,req.pk,'approve')

    def test_recheck_on_approval(self):
        req=self.proposal()
        Lesson.objects.create(group=self.other_group,teacher=self.other,room=self.room,
            subject=self.subject,date=self.start,slot=2,kind='lab',status='live')
        with self.assertRaises(ValidationError):
            ops.resolve(self.planner,req.pk,'approve')
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.slot,1)
        self.assertEqual(Move.objects.get().status,'new')

    def test_request_permissions(self):
        req=self.proposal()
        with self.assertRaises(PermissionDenied):
            ops.resolve(self.other,req.pk,'withdraw')
        with self.assertRaises(PermissionDenied):
            ops.resolve(self.teacher,req.pk,'approve')
        with self.assertRaises(ValidationError):
            self.proposal()
        with self.assertRaises(ValidationError):
            ops.transition(self.planner,self.lesson.pk,'cancel')
        ops.resolve(self.teacher,req.pk,'withdraw')
        self.assertEqual(Move.objects.get().status,'withdrawn')

    def test_rejection(self):
        req=self.proposal()
        with self.assertRaises(ValidationError):
            ops.resolve(self.planner,req.pk,'reject','')
        ops.resolve(self.planner,req.pk,'reject','Время не подходит')
        self.assertEqual(Move.objects.get().status,'rejected')
        self.assertTrue(self.teacher.notices.exists())

    def test_private_views(self):
        self.client.force_login(self.student)
        for url in ['/stats/','/moves/','/journal/','/lessons/add/','/stats/week.csv']:
            self.assertEqual(self.client.get(url).status_code,403)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('propose',args=[self.lesson.pk])).status_code,404)

    def test_favorite_notice(self):
        self.client.force_login(self.student)
        self.client.post(reverse('subscribe',args=[self.other_group.pk]))
        self.assertTrue(self.student.favorites.filter(pk=self.other_group.pk).exists())
        self.teacher.notices.create(message='Только преподавателю')
        self.assertNotContains(self.client.get('/notices/'),'Только преподавателю')

    def test_dashboard_and_reports(self):
        self.proposal()
        self.client.force_login(self.planner)
        for url in ['/stats/','/moves/','/journal/','/lessons/add/','/stats/week.csv','/cabinet/',
                    '/profile/',reverse('event',args=[Event.objects.first().pk])]:
            self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(stats(self.start)['totals']['spare'],3)