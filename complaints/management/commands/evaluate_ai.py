from django.core.management.base import BaseCommand

from complaints import ai
from complaints.classifier import predict_category, read_posts
from complaints.models import Category


class Command(BaseCommand):
    help = "Measure the AI helper on labeled test posts that are not used for training."

    def handle(self, *args, **options):
        posts = read_posts("test_posts.csv")
        categories = list(Category.objects.all())
        if not categories:
            self.stderr.write("No categories found. Run seed_demo first.")
            return

        def share(name, passed):
            for label, group in (("All", None), ("English", "en"), ("Malay", "ms")):
                rows = [ok for post, ok in passed if group in (None, post["language"])]
                self.stdout.write(
                    f"  {name:<24}{label:<9}{sum(rows):>3} of {len(rows):<4}{sum(rows) / len(rows):.0%}"
                )

        old, new, priority = [], [], []
        for post in posts:
            text = post["text"].lower()
            before = ai.suggest_category_by_keywords(text, categories)
            after, _ = predict_category(text, categories, use_reviewed=False)
            old.append((post, bool(before) and before.name == post["category"]))
            new.append((post, after == post["category"]))
            priority.append((post, ai.suggest_priority(text) == post["priority"]))

        self.stdout.write(f"Test posts: {len(posts)}")
        share("Category, first version", old)
        share("Category, new version", new)
        share("Priority, new version", priority)
        self.stdout.write("\nPosts the new version got wrong:")
        for post, ok in new:
            if not ok:
                guess, _ = predict_category(post["text"], categories, use_reviewed=False)
                self.stdout.write(f"  [{post['language']}] {post['text']}\n      expected {post['category']}, got {guess}")
