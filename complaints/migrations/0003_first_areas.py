from django.db import migrations

AREAS = [
    "College 12", "Main Library", "Faculty Cafe", "Lecture Halls", "College Gate", "Parking Area",
]
# Old posts have free text only. These names help to find the right area for them.
ALIASES = {
    "College 12": ["kolej 12", "college 12"],
    "Main Library": ["main library", "library", "perpustakaan"],
    "Faculty Cafe": ["cafe fakulti", "faculty cafe", "cafe", "kafe"],
    "Lecture Halls": ["dewan kuliah", "lecture halls", "lecture hall"],
    "College Gate": ["college gate", "gate"],
    "Parking Area": ["parking area", "parking"],
}


def add_areas(apps, schema_editor):
    Area = apps.get_model("complaints", "Area")
    Complaint = apps.get_model("complaints", "Complaint")
    areas = {}
    for position, name in enumerate(AREAS, start=1):
        areas[name], _ = Area.objects.get_or_create(name=name, defaults={"position": position})
    other, _ = Area.objects.get_or_create(name="Other", defaults={"position": 99})

    for complaint in Complaint.objects.filter(area=None):
        old = complaint.location.strip()
        area, place = other, old
        for name, words in ALIASES.items():
            word = next((w for w in words if w in old.lower()), None)
            if word:
                area = areas[name]
                if old.lower().startswith(word):
                    # "Kolej 12, Level 2" becomes the area College 12 and the place Level 2.
                    place = old[len(word):].lstrip(" ,")
                break
        # update() keeps the old "updated at" time.
        Complaint.objects.filter(pk=complaint.pk).update(area=area, location=place)


class Migration(migrations.Migration):
    dependencies = [("complaints", "0002_areas_and_supports")]
    operations = [migrations.RunPython(add_areas, migrations.RunPython.noop)]
