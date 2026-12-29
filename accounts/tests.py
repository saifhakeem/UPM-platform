from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class ProfileTests(TestCase):
    def setUp(self):
        self.ali = User.objects.create_user("ali", "ali@x.com", "pass12345", first_name="Ali")
        self.siti = User.objects.create_user("siti", "siti@x.com", "pass12345", first_name="Siti")
        self.client.login(username="ali", password="pass12345")
        self.url = reverse("profile")

    def test_login_required(self):
        self.client.logout()
        for name in ("profile", "password_change"):
            url = reverse(name)
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_profile_shows_own_details(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "ali@x.com")
        self.assertNotContains(resp, "siti@x.com")

    def test_update_name_and_email(self):
        resp = self.client.post(self.url, {"full_name": "Ali Hassan", "email": "New@x.com"})
        self.assertRedirects(resp, self.url)
        self.ali.refresh_from_db()
        self.assertEqual(self.ali.display_name, "Ali Hassan")
        self.assertEqual(self.ali.email, "new@x.com")

    def test_can_keep_same_email(self):
        resp = self.client.post(self.url, {"full_name": "Ali B", "email": "ali@x.com"})
        self.assertRedirects(resp, self.url)

    def test_email_of_another_user_rejected(self):
        resp = self.client.post(self.url, {"full_name": "Wrong Name", "email": "SITI@x.com"})
        self.assertContains(resp, "An account with this email already exists.")
        self.assertEqual(resp.context["user"].display_name, "Ali")
        self.ali.refresh_from_db()
        self.assertEqual(self.ali.email, "ali@x.com")

    def test_resident_cannot_change_role_or_username(self):
        self.client.post(self.url, {
            "full_name": "Ali", "email": "ali@x.com", "role": "admin",
            "is_superuser": "on", "username": "boss",
        })
        self.ali.refresh_from_db()
        self.assertFalse(self.ali.is_platform_admin)
        self.assertEqual(self.ali.username, "ali")

    def test_admin_can_open_profile(self):
        User.objects.create_user("boss", "boss@x.com", "pass12345", role=User.Role.ADMIN)
        self.client.login(username="boss", password="pass12345")
        self.assertContains(self.client.get(self.url), "Responses written")

    def test_change_password(self):
        data = {"old_password": "pass12345", "new_password1": "N3w-strong-pass", "new_password2": "N3w-strong-pass"}
        resp = self.client.post(reverse("password_change"), data)
        self.assertRedirects(resp, self.url)  # still logged in
        self.ali.refresh_from_db()
        self.assertTrue(self.ali.check_password("N3w-strong-pass"))

    def test_wrong_old_password_rejected(self):
        data = {"old_password": "wrong", "new_password1": "N3w-strong-pass", "new_password2": "N3w-strong-pass"}
        self.assertEqual(self.client.post(reverse("password_change"), data).status_code, 200)
        self.ali.refresh_from_db()
        self.assertTrue(self.ali.check_password("pass12345"))
