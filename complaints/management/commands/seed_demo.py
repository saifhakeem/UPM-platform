import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from complaints import ai
from complaints.models import AdminResponse, Area, Category, Comment, Complaint

User = get_user_model()

CATEGORIES = {
    "Facilities & Maintenance": (
        "Broken or damaged facilities, repairs",
        "broken, leak, light, aircond, air conditioner, toilet, door, window, repair, damaged, lift, fan",
    ),
    "Safety & Security": (
        "Personal safety, theft, hazards",
        "safety, unsafe, theft, stolen, dark, cctv, security, harass, danger, accident, fire",
    ),
    "Cleanliness & Environment": (
        "Rubbish, drains, pests, hygiene",
        "rubbish, garbage, trash, dirty, smell, drain, flood, pest, cockroach, litter, mosquito",
    ),
    "Transport & Parking": (
        "Buses, roads, parking",
        "parking, bus, traffic, road, pothole, shuttle, vehicle, bicycle",
    ),
    "IT & Internet": (
        "Wi-Fi, portals, online systems",
        "wifi, wi-fi, internet, network, portal, website, login, system, slow",
    ),
    "Community Suggestions": (
        "Ideas, events and improvements",
        "suggest, suggestion, idea, improve, event, programme, activity, request",
    ),
    "Other": ("Anything else", ""),
}

DEMO_COMPLAINTS = [
    ("ali", "Broken light in Kolej corridor",
     "The corridor light on level 2 has been broken for a week. It is very dark at night and unsafe to walk.",
     "College 12", "Level 2", Complaint.Status.IN_REVIEW),
    ("siti", "Wi-Fi very slow at the library",
     "The internet in the library is extremely slow during the afternoon. Online submissions keep failing.",
     "Main Library", "", Complaint.Status.SUBMITTED),
    ("ali", "Rubbish not collected near cafe",
     "Rubbish bins near the cafe overflow and there is a bad smell. Cockroaches are appearing.",
     "Faculty Cafe", "", Complaint.Status.RESOLVED),
    ("siti", "Suggestion: more bicycle racks",
     "I would like to suggest adding more bicycle racks near the lecture halls to encourage cycling.",
     "Lecture Halls", "", Complaint.Status.SUBMITTED),
]


class Command(BaseCommand):
    help = "Create demo categories, users and complaints (safe to run more than once)."

    def handle(self, *args, **options):
        admin_password = os.environ.get("DEMO_ADMIN_PASSWORD", "admin12345")
        resident_password = os.environ.get("DEMO_RESIDENT_PASSWORD", "resident12345")
        if settings.PUBLIC_DEMO and "DEMO_ADMIN_PASSWORD" not in os.environ:
            raise CommandError("Set DEMO_ADMIN_PASSWORD before you seed a public website.")
        if settings.PUBLIC_DEMO and "DEMO_RESIDENT_PASSWORD" not in os.environ:
            raise CommandError("Set DEMO_RESIDENT_PASSWORD before you seed a public website.")

        for name, (desc, keywords) in CATEGORIES.items():
            Category.objects.update_or_create(
                name=name, defaults={"description": desc, "keywords": keywords}
            )

        admin, created = User.objects.get_or_create(
            username="admin", defaults={"email": "admin@example.com", "first_name": "Platform Admin"}
        )
        if created:
            admin.set_password(admin_password)
        admin.role = User.Role.ADMIN
        admin.is_staff = True
        admin.is_superuser = True
        admin.save()

        residents = {}
        for username, full_name in (("ali", "Ali Hassan"), ("siti", "Siti Aminah")):
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"email": f"{username}@example.com", "first_name": full_name},
            )
            if created:
                user.set_password(resident_password)
                user.save()
            residents[username] = user

        if not Complaint.objects.exists():
            for username, title, description, area_name, location, status in DEMO_COMPLAINTS:
                area = Area.objects.filter(name=area_name).first()
                result = ai.analyse(title, description, area=area)
                complaint = Complaint.objects.create(
                    user=residents[username],
                    title=title,
                    description=description,
                    area=area,
                    location=location,
                    category=result["category"] or Category.objects.get(name="Other"),
                    priority=result["priority"],
                    status=status,
                    ai_category=result["category"],
                    ai_priority=result["priority"],
                    ai_summary=result["summary"],
                )
                if status != Complaint.Status.SUBMITTED:
                    AdminResponse.objects.create(
                        complaint=complaint,
                        admin=admin,
                        message="Thank you for reporting. Our team has taken action on this.",
                        status_after=status,
                    )
                Comment.objects.create(
                    complaint=complaint,
                    author=residents["siti" if username == "ali" else "ali"],
                    text="I have noticed this too.",
                )

        logins = "The passwords are in .env" if settings.PUBLIC_DEMO else (
            "Admin: admin / admin12345 | Residents: ali, siti / resident12345"
        )
        self.stdout.write(self.style.SUCCESS(f"Demo data ready. {logins}"))
