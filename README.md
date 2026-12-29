# AI Community Participation Platform (Django)

Residents submit complaints (with photos), the AI assistant suggests a category / priority /
summary and flags duplicates, admins review, respond and change status, and the community can comment.

## Run locally
```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py makemigrations accounts complaints
python manage.py migrate
python manage.py seed_demo        # demo categories, users and complaints
python manage.py runserver
```
Open http://127.0.0.1:8000

Demo logins (on your own computer only, the public website uses other passwords):
- Admin: `admin` / `admin12345`
- Residents: `ali` or `siti` / `resident12345`

## Run the tests
```bash
python manage.py test
```

## Test the AI helper
```bash
python manage.py evaluate_ai
```
This checks the AI helper on 60 labeled posts in `complaints/ai_data/test_posts.csv` (36 English, 24 Malay).
The classifier learns from `training_posts.csv` and never sees the test posts.

## UPM logo and colours
- Put the official logo at `static/img/upm-logo.png` (a text "UPM" badge shows until it exists).
- Colours are defined once as CSS variables at the top of `static/css/upm.css`
  (UPM identity: red, grey, white). Replace the hex values there if you have the official codes.

## Areas and repeated problems
- A resident picks an area from a list. The form then shows the open complaints in that area.
- "I have the same problem" joins an existing complaint, so the same problem is not sent twice.
- The admin sees how many residents have each problem. New areas can be added at `/admin/`.

## Structure
- `accounts/` custom User (role: resident / admin), registration, login, profile page, password change, role-based redirect, tests
- `complaints/` models (Category, Complaint, ComplaintPhoto, Comment, AdminResponse), forms, views,
  `ai.py` (offline AI assistant), `classifier.py` (Naive Bayes model in plain Python),
  `ai_data/` (training and test posts), `seed_demo` and `evaluate_ai` commands, tests
- `templates/`, `static/` Bootstrap 5 UI with the UPM theme

## Put it online (PythonAnywhere)
1. On the Web tab, add a web app with Manual configuration and Python 3.13.
2. In a Bash console, clone this repository and run `bash deploy/pythonanywhere_setup.sh`.
   If you chose another Python version, add it, for example `bash deploy/pythonanywhere_setup.sh python3.12`.
3. Copy the values that the script prints to the Web tab, and click Reload.

To update the website later, run `git pull`, run the script again, and click Reload.

The script makes a random secret key and random demo passwords, and saves them in `.env`. This file is never
uploaded to GitHub. With `DJANGO_DEBUG=0`, the website shows a "Prototype" label and no university branding.

## Known limits of the public version
- There is no email check at sign-up and no password reset by email.
- A photo of a private complaint has a random name, but anyone who has its exact link can open it.
- One resident can send 10 complaints and 30 comments per hour.
