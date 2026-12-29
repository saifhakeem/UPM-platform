from datetime import timedelta
from io import BytesIO, StringIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from PIL import Image

from . import ai
from .classifier import predict_category, read_posts, training_examples
from .models import AdminResponse, Area, Category, Complaint, Support

User = get_user_model()


class BaseCase(TestCase):
    def setUp(self):
        self.facilities = Category.objects.create(
            name="Facilities", keywords="broken, light, leak, toilet"
        )
        self.it = Category.objects.create(name="IT", keywords="wifi, internet, portal")
        self.resident = User.objects.create_user("ali", "ali@x.com", "pass12345", first_name="Ali")
        self.other = User.objects.create_user("siti", "siti@x.com", "pass12345")
        self.admin = User.objects.create_user(
            "boss", "boss@x.com", "pass12345", role=User.Role.ADMIN
        )

    def make_complaint(self, user=None, **kw):
        defaults = dict(
            user=user or self.resident, title="Broken light", category=self.facilities,
            description="The light in the corridor is broken.",
        )
        defaults.update(kw)
        return Complaint.objects.create(**defaults)


class AuthTests(BaseCase):
    def test_registration_creates_resident(self):
        resp = self.client.post(reverse("register"), {
            "full_name": "New User", "email": "new@x.com", "username": "newuser",
            "password1": "S0me-strong-pass", "password2": "S0me-strong-pass",
        })
        self.assertRedirects(resp, reverse("login"))
        user = User.objects.get(username="newuser")
        self.assertEqual(user.role, User.Role.RESIDENT)

    def test_duplicate_email_rejected(self):
        resp = self.client.post(reverse("register"), {
            "full_name": "Dup", "email": "ALI@x.com", "username": "dup",
            "password1": "S0me-strong-pass", "password2": "S0me-strong-pass",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="dup").exists())

    def test_role_based_redirect(self):
        self.client.login(username="boss", password="pass12345")
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("admin_dashboard"))
        self.client.login(username="ali", password="pass12345")
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("user_dashboard"))

    def test_resident_cannot_open_admin_dashboard(self):
        self.client.login(username="ali", password="pass12345")
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)

    def test_anonymous_redirected_to_login(self):
        resp = self.client.get(reverse("complaint_create"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp.url)


class ComplaintTests(BaseCase):
    def test_create_complaint_sets_status_and_ai_fields(self):
        self.client.login(username="ali", password="pass12345")
        resp = self.client.post(reverse("complaint_create"), {
            "title": "Broken light at block C",
            "category": self.facilities.pk,
            "area": Area.objects.get(name="Other").pk,
            "location": "Block C",
            "description": "The corridor light is broken and it is unsafe at night.",
            "is_public": "on",
        })
        c = Complaint.objects.get()
        self.assertRedirects(resp, c.get_absolute_url())
        self.assertEqual(c.status, Complaint.Status.SUBMITTED)
        self.assertEqual(c.user, self.resident)
        self.assertEqual(c.ai_category, self.facilities)
        self.assertEqual(c.priority, Complaint.Priority.URGENT)  # "unsafe"

    def test_private_complaint_hidden_from_others(self):
        c = self.make_complaint(is_public=False)
        self.client.login(username="siti", password="pass12345")
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 403)
        self.client.login(username="boss", password="pass12345")
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 200)

    def test_only_owner_can_edit_while_submitted(self):
        c = self.make_complaint()
        self.client.login(username="siti", password="pass12345")
        self.assertEqual(self.client.get(reverse("complaint_edit", args=[c.pk])).status_code, 404)
        c.status = Complaint.Status.IN_REVIEW
        c.save()
        self.client.login(username="ali", password="pass12345")
        resp = self.client.get(reverse("complaint_edit", args=[c.pk]))
        self.assertRedirects(resp, c.get_absolute_url())


class CommentAndResponseTests(BaseCase):
    def test_comment_added_and_empty_rejected(self):
        c = self.make_complaint()
        self.client.login(username="siti", password="pass12345")
        self.client.post(reverse("comment_add", args=[c.pk]), {"text": "Same here"})
        self.client.post(reverse("comment_add", args=[c.pk]), {"text": "   "})
        self.assertEqual(c.comments.count(), 1)

    def test_admin_response_updates_status(self):
        c = self.make_complaint()
        self.client.login(username="boss", password="pass12345")
        self.client.post(reverse("respond", args=[c.pk]), {
            "category": c.category_id, "status": "resolved", "priority": "low",
            "message": "Fixed today.",
        })
        c.refresh_from_db()
        self.assertEqual(c.status, Complaint.Status.RESOLVED)
        self.assertEqual(c.responses.count(), 1)

    def test_admin_can_correct_category(self):
        c = self.make_complaint(ai_category=self.facilities)
        self.client.login(username="boss", password="pass12345")
        self.assertContains(self.client.get(c.get_absolute_url()), 'name="category"')
        self.client.post(reverse("respond", args=[c.pk]), {
            "category": self.it.pk, "status": "in_review", "priority": "high",
            "message": "We moved this to IT.",
        })
        c.refresh_from_db()
        self.assertEqual(c.category, self.it)
        self.assertEqual(c.ai_category, self.facilities)  # the AI suggestion is kept

    def test_invalid_category_changes_nothing(self):
        c = self.make_complaint()
        self.client.login(username="boss", password="pass12345")
        self.client.post(reverse("respond", args=[c.pk]), {
            "category": 99999, "status": "resolved", "priority": "low", "message": "x",
        })
        c.refresh_from_db()
        self.assertEqual(c.status, Complaint.Status.SUBMITTED)
        self.assertEqual(c.responses.count(), 0)

    def test_resident_cannot_respond(self):
        c = self.make_complaint()
        self.client.login(username="ali", password="pass12345")
        resp = self.client.post(reverse("respond", args=[c.pk]), {
            "status": "resolved", "priority": "low", "message": "x",
        })
        self.assertEqual(resp.status_code, 403)
        c.refresh_from_db()
        self.assertEqual(c.status, Complaint.Status.SUBMITTED)


class AdminFilterTests(BaseCase):
    def test_filters_combine(self):
        self.make_complaint(title="Wifi down", category=self.it, priority="high")
        self.make_complaint(title="Leak", status=Complaint.Status.RESOLVED)
        self.client.login(username="boss", password="pass12345")
        resp = self.client.get(reverse("admin_dashboard"), {"category": self.it.pk, "priority": "high"})
        self.assertEqual([c.title for c in resp.context["page"]], ["Wifi down"])
        resp = self.client.get(reverse("admin_dashboard"), {"status": "resolved"})
        self.assertEqual([c.title for c in resp.context["page"]], ["Leak"])


class AITests(BaseCase):
    def test_category_priority_summary(self):
        r = ai.analyse("Wifi problem", "The internet portal is slow. Please fix.")
        self.assertEqual(r["category"], self.it)
        self.assertEqual(r["summary"], "The internet portal is slow.")

    def test_duplicate_detection(self):
        first = self.make_complaint(
            title="Broken corridor light level two",
            description="Corridor light level two broken since Monday",
        )
        dup = ai.find_duplicate(
            "Corridor light broken level two", "Light in corridor level two is broken", self.facilities
        )
        self.assertEqual(dup, first)


class ClassifierTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def category(self, text):
        return ai.suggest_category(text.lower())

    def test_english_and_malay_posts(self):
        self.assertEqual(self.category("The wifi is down").name, "IT & Internet")
        self.assertEqual(self.category("Sampah tidak dikutip").name, "Cleanliness & Environment")
        self.assertEqual(self.category("Lampu koridor rosak").name, "Facilities & Maintenance")

    def test_malay_urgent_words(self):
        self.assertEqual(ai.suggest_priority("ada kebakaran di dapur"), Complaint.Priority.URGENT)

    def test_unknown_words_give_no_category(self):
        self.assertIsNone(self.category("zzz qqq"))

    def test_deleted_category_is_never_suggested(self):
        Complaint.objects.filter(category__name="IT & Internet").delete()
        Category.objects.filter(name="IT & Internet").delete()
        guess = self.category("The wifi is down")
        self.assertTrue(guess is None or guess.name != "IT & Internet")

    def test_new_category_works_with_keywords_only(self):
        Category.objects.create(name="Health", keywords="clinic, doctor")
        self.assertEqual(self.category("clinic has no doctor").name, "Health")

    def test_learns_from_reviewed_complaints(self):
        admin, ali = User.objects.get(username="admin"), User.objects.get(username="ali")
        target = Category.objects.get(name="Community Suggestions")
        self.assertIsNone(self.category("xylophone quokka"))
        c = Complaint.objects.create(
            user=ali, title="Xylophone quokka", description="xylophone quokka", category=target
        )
        self.assertIsNone(self.category("xylophone quokka"))  # not reviewed yet
        AdminResponse.objects.create(complaint=c, admin=admin, message="ok", status_after="in_review")
        self.assertEqual(self.category("xylophone quokka"), target)

    def test_new_version_reaches_target_on_unseen_posts(self):
        posts = read_posts("test_posts.csv")
        train = {text for _, text in training_examples()}
        self.assertFalse(train & {p["text"] for p in posts})
        cats = list(Category.objects.all())
        right = sum(
            predict_category(p["text"], cats, use_reviewed=False)[0] == p["category"] for p in posts
        )
        self.assertGreaterEqual(right / len(posts), 0.8)

    def test_evaluate_command_runs(self):
        out = StringIO()
        call_command("evaluate_ai", stdout=out)
        self.assertIn("Test posts: 60", out.getvalue())


class PublicWebsiteTests(BaseCase):
    text = {
        "title": "Broken purple lamp upstairs",
        "description": "Broken purple lamp upstairs near kitchen",
    }

    def post(self, **extra):
        data = {
            **self.text,
            "category": self.facilities.pk,
            "area": Area.objects.get(name="Main Library").pk,
            **extra,
        }
        return self.client.post(reverse("complaint_create"), data)

    def test_private_complaint_is_not_shown_as_similar(self):
        c = Complaint.objects.create(
            user=self.resident, category=self.facilities, is_public=False, **self.text
        )
        self.client.force_login(self.other)
        self.assertIsNone(self.client.get(reverse("ai_suggest"), self.text).json()["duplicate"])
        c.is_public = True
        c.save()
        self.assertIsNotNone(self.client.get(reverse("ai_suggest"), self.text).json()["duplicate"])

    @override_settings(MAX_COMPLAINTS_PER_HOUR=1)
    def test_complaint_limit(self):
        self.client.force_login(self.resident)
        self.post()
        self.post()
        self.assertEqual(Complaint.objects.count(), 1)

    @override_settings(MAX_COMMENTS_PER_HOUR=1)
    def test_comment_limit(self):
        c = Complaint.objects.create(user=self.resident, category=self.facilities, **self.text)
        self.client.force_login(self.resident)
        for _ in range(2):
            self.client.post(reverse("comment_add", args=[c.pk]), {"text": "hello"})
        self.assertEqual(c.comments.count(), 1)

    def test_photo_is_smaller_and_has_no_metadata(self):
        raw = BytesIO()
        exif = Image.Exif()
        exif[0x010E] = "secret place"
        Image.new("RGB", (3000, 2000), "red").save(raw, "JPEG", exif=exif)
        photo = SimpleUploadedFile("my house.jpg", raw.getvalue(), content_type="image/jpeg")
        self.client.force_login(self.resident)
        with TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            self.post(photos=photo)
            saved = Complaint.objects.get().photos.get().image
            self.assertNotIn("house", saved.name)
            with Image.open(saved.path) as image:
                self.assertEqual(max(image.size), 1600)
                self.assertFalse(image.getexif())

    @override_settings(PUBLIC_DEMO=True)
    def test_public_copy_has_label_and_no_university_branding(self):
        page = self.client.get(reverse("login")).content.decode()
        self.assertIn("Prototype", page)
        self.assertIn("Student project by Group 4", page)
        self.assertNotIn("UPM", page)
        self.assertNotIn("Universiti Putra Malaysia", page)

    @override_settings(PUBLIC_DEMO=True)
    def test_public_copy_never_uses_default_passwords(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())


class AdminOrderTests(BaseCase):
    def add(self, title, priority, status, days_ago):
        c = Complaint.objects.create(
            user=self.resident, category=self.facilities, title=title, description="text",
            priority=priority, status=status,
        )
        Complaint.objects.filter(pk=c.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago)
        )

    def test_open_urgent_complaints_come_first_whatever_the_date(self):
        self.add("new low", "low", "submitted", 0)
        self.add("old urgent", "urgent", "submitted", 30)
        self.add("resolved urgent", "urgent", "resolved", 0)
        self.add("newer urgent", "urgent", "in_review", 5)
        self.add("high", "high", "submitted", 1)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(
            [c.title for c in response.context["page"]],
            ["newer urgent", "old urgent", "high", "new low", "resolved urgent"],
        )
        self.assertContains(response, "table-danger", count=2)


class AreaTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.library = Area.objects.get(name="Main Library")
        self.college = Area.objects.get(name="College 12")

    def add(self, title="Lamp is broken", user=None, area=None, **extra):
        values = {"category": self.facilities, "description": "text", **extra}
        return Complaint.objects.create(
            user=user or self.other, title=title, area=area or self.library, **values
        )

    def nearby(self, **params):
        params = {"area": self.library.pk, **params}
        return self.client.get(reverse("nearby"), params).json()

    def test_nearby_shows_open_posts_of_that_area_only(self):
        self.add("wifi", category=self.it)
        self.add("lamp")
        self.add("in college", area=self.college)
        self.add("done", status="resolved")
        self.add("secret", is_public=False)
        self.add("my secret", user=self.resident, is_public=False)
        self.client.force_login(self.resident)
        data = self.nearby(category=self.facilities.pk)
        titles = [item["title"] for item in data["items"]]
        self.assertEqual(data["total"], 3)
        self.assertEqual(set(titles), {"wifi", "lamp", "my secret"})
        self.assertEqual(titles[-1], "wifi")  # the same category comes first
        states = {item["title"]: item["state"] for item in data["items"]}
        self.assertEqual(states, {"wifi": "open", "lamp": "open", "my secret": "own"})
        self.client.force_login(self.admin)
        self.assertEqual({i["state"] for i in self.nearby()["items"]}, {"view"})

    def test_nearby_is_empty_for_other_or_wrong_area(self):
        other = Area.objects.get(name="Other")
        self.add(area=other)
        self.client.force_login(self.resident)
        for value in (other.pk, "", "x", 9999):
            self.assertEqual(self.nearby(area=value)["total"], 0)

    def test_resident_joins_once_and_can_leave(self):
        c = self.add()
        url = reverse("support_toggle", args=[c.pk])
        self.client.force_login(self.resident)
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(c.supports.count(), 1)
        item = self.nearby()["items"][0]
        self.assertEqual((item["affected"], item["state"]), (2, "joined"))
        self.assertContains(self.client.get(reverse("user_dashboard")), "Problems I also have")
        self.assertContains(self.client.get(c.get_absolute_url()), "2 residents have this problem")
        self.client.post(url, {"action": "leave"})
        self.assertEqual(c.supports.count(), 0)

    def test_who_cannot_join(self):
        self.client.force_login(self.resident)
        blocked = [
            self.add(user=self.resident),
            self.add(is_public=False),
            self.add(status="resolved"),
        ]
        for c in blocked:
            response = self.client.post(reverse("support_toggle", args=[c.pk]))
            self.assertEqual(response.status_code, 403)
        self.assertEqual(Support.objects.count(), 0)

    def test_owner_cannot_delete_a_post_that_others_joined(self):
        c = self.add(user=self.resident)
        Support.objects.create(complaint=c, user=self.other)
        self.client.force_login(self.resident)
        self.client.post(reverse("complaint_delete", args=[c.pk]))
        self.assertTrue(Complaint.objects.filter(pk=c.pk).exists())

    def test_admin_sees_most_affected_first_and_filters_by_area(self):
        busy = self.add("busy")
        self.add("new")
        self.add("college", area=self.college)
        Support.objects.create(complaint=busy, user=self.resident)
        self.client.force_login(self.admin)
        page = self.client.get(reverse("admin_dashboard"), {"area": self.library.pk})
        rows = [(c.title, c.affected) for c in page.context["page"]]
        self.assertEqual(rows, [("busy", 2), ("new", 1)])

    def test_same_words_in_another_area_are_not_a_duplicate(self):
        text = {"title": "Corridor light broken", "description": "The corridor light is broken"}
        self.add(title=text["title"], description=text["description"])
        same = ai.find_duplicate(**text, area=self.library)
        far = ai.find_duplicate(**text, area=self.college)
        self.assertIsNotNone(same)
        self.assertIsNone(far)

    def test_area_is_required(self):
        self.client.force_login(self.resident)
        response = self.client.post(
            reverse("complaint_create"),
            {"title": "x", "description": "y", "category": self.it.pk},
        )
        self.assertIn("area", response.context["form"].errors)


class AiVisibilityTests(BaseCase):
    def test_admin_table_marks_only_values_that_differ_from_the_ai(self):
        c = Complaint.objects.create(
            user=self.resident, category=self.facilities, title="Lamp", description="text",
            priority="high", ai_category=self.facilities, ai_priority="high",
        )
        self.client.force_login(self.admin)
        url, mark = reverse("admin_dashboard"), 'title="The AI suggested something else"'
        self.assertNotContains(self.client.get(url), mark)
        Complaint.objects.filter(pk=c.pk).update(category=self.it, priority="low")
        page = self.client.get(url)
        self.assertContains(page, mark, count=2)
        self.assertContains(page, f"AI: {self.facilities}")
        self.assertContains(page, "AI: High")
        # No AI suggestion was saved, so there is nothing to compare
        Complaint.objects.filter(pk=c.pk).update(ai_category=None, ai_priority="")
        self.assertNotContains(self.client.get(url), mark)

    def test_form_explains_the_ai_before_writing(self):
        self.client.force_login(self.resident)
        self.assertContains(self.client.get(reverse("complaint_create")), "the AI will suggest")

    def test_short_description_without_a_title_gets_a_suggestion(self):
        self.client.force_login(self.resident)
        url = reverse("ai_suggest")
        data = self.client.get(url, {"title": "", "description": "fire"}).json()
        self.assertTrue(data["ready"])
        self.assertEqual(data["priority"], "urgent")
        self.assertFalse(self.client.get(url, {"description": " a "}).json()["ready"])
