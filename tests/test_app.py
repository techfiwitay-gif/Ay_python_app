import base64
import importlib
import json
import sys
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import smtplib
from werkzeug.security import generate_password_hash


@pytest.fixture()
def app_module(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("INSIGHTS_DATABASE_URL", f"sqlite:///{tmp_path / 'insights.db'}")
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.delenv("GMAIL_PASSWORD", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("AUTO_POST_GITHUB_TOKEN", raising=False)

    for module_name in ["main", "models"]:
        sys.modules.pop(module_name, None)

    main = importlib.import_module("main")
    main.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)

    with main.app.app_context():
        main.db.drop_all()
        main.db.create_all()

    yield main

    with main.app.app_context():
        main.db.session.remove()
        main.db.drop_all()


@pytest.fixture()
def client(app_module):
    return app_module.app.test_client()


def create_user(main, email="admin@example.com", name="Admin", password="password123", role="user", email_verified=True):
    user = main.Users(
        email=email,
        name=name,
        password=generate_password_hash(password, method="pbkdf2:sha256", salt_length=8),
        role=role,
        email_verified=email_verified,
    )
    main.db.session.add(user)
    main.db.session.commit()
    return user


def create_post(main, author, title="Flask Search", subtitle="A useful tutorial", body="<p>Hello Flask search world.</p>"):
    post = main.BlogPost(
        title=title,
        subtitle=subtitle,
        body=body,
        img_url="https://example.com/image.jpg",
        author=author,
        date="April 26, 2026",
        published_at="April 26, 2026 09:15 AM",
    )
    main.db.session.add(post)
    main.db.session.commit()
    return post


def login(client, email="admin@example.com", password="password123"):
    return client.post(
        "/admin",
        data={"email": email, "password": password, "login": "Log in"},
        follow_redirects=True,
    )


def test_journal_shows_empty_state(client):
    response = client.get("/journal")

    assert response.status_code == 200
    assert b"The journal is ready" in response.data
    assert b"Technology journal" in response.data


def test_adsense_verification_is_available_sitewide(client):
    adsense_script = (
        b"https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?"
        b"client=ca-pub-8752752499271631"
    )

    for path in ("/", "/journal", "/products", "/about", "/contact", "/archive"):
        response = client.get(path)
        assert response.status_code == 200
        assert b'name="google-adsense-account"' in response.data
        assert (adsense_script in response.data) == (path in ("/journal", "/archive"))

    ads_txt = client.get("/ads.txt")
    assert ads_txt.status_code == 200
    assert ads_txt.content_type == "text/plain; charset=utf-8"
    assert ads_txt.data == b"google.com, pub-8752752499271631, DIRECT, f08c47fec0942fa0\n"


def test_journal_posts_archive_after_four_weeks(client, app_module):
    reference_time = datetime.now()

    with app_module.app.app_context():
        author = create_user(app_module)
        current_post = create_post(app_module, author, title="Still Current")
        archived_post = create_post(app_module, author, title="Now Archived")
        current_post.published_at = (reference_time - timedelta(days=27)).strftime("%B %d, %Y %I:%M %p")
        archived_post.published_at = (reference_time - timedelta(days=29)).strftime("%B %d, %Y %I:%M %p")
        app_module.db.session.commit()

    homepage = client.get("/journal")
    archive = client.get("/archive")

    assert b"Still Current" in homepage.data
    assert b"Now Archived" not in homepage.data
    assert b"Still Current" not in archive.data
    assert b"Now Archived" in archive.data


def test_ay_logo_is_used_across_brand_surfaces(client, app_module):
    logo_path = b"/static/img/android-chrome-192.png"

    homepage = client.get("/")
    login_page = client.get("/admin")

    with app_module.app.app_context():
        author = create_user(app_module)
        post = create_post(app_module, author)
        post_id = post.id

    post_page = client.get(f"/post/{post_id}")

    assert homepage.data.count(logo_path) >= 2
    assert login_page.data.count(logo_path) >= 3
    assert post_page.data.count(logo_path) >= 3
    assert b'<span class="brand-mark"' not in homepage.data
    assert b'<span class="login-brand-mark"' not in login_page.data
    assert b"<small>by Ayncode LLC</small>" not in homepage.data


def test_footer_has_no_archive_or_social_shortcuts(client):
    response = client.get("/")
    assert b'class="footer-actions"' not in response.data
    assert b'class="footer-icon"' not in response.data
    assert b'aria-label="Archive"' not in response.data
    assert b'fab fa-twitter' not in response.data
    assert b'aria-label="Footer navigation"' in response.data
    assert b">Privacy</a>" in response.data
    assert b">Terms of Use</a>" in response.data


def test_public_pages_share_company_positioning(client):
    homepage = client.get("/")
    about_page = client.get("/about")
    products_page = client.get("/products")
    contact_page = client.get("/contact")

    assert b"We build software" in homepage.data
    assert b"/go/getreep" in homepage.data
    assert b"/go/vocalframe" in homepage.data
    assert b'property="og:image"' in homepage.data
    assert b"Founder-led product studio" in homepage.data
    assert b"Ayotunde Oyeniyi" in homepage.data
    assert b'href="/work-with-us"' in products_page.data
    assert b"Software" in about_page.data
    assert b"Software that makes complex things feel simple" in products_page.data
    assert b"How can we help?" in contact_page.data
    assert b"Customer support" in contact_page.data
    assert b'name="topic" required' in contact_page.data
    assert b'name="phone" required' not in contact_page.data
    assert b"Get product-specific support" in contact_page.data
    assert b"Common support topics" in contact_page.data
    assert b"Replies typically arrive within 1\xe2\x80\x932 business days" in contact_page.data
    assert b'/static/img/getreep/getreep-app-icon-v205.png' in contact_page.data
    assert b'/static/img/vocalframe-app-icon-v205.png' in contact_page.data
    assert b'contact-bg.jpg' not in contact_page.data
    assert b"Ayncode LLC" not in homepage.data.split(b"<footer>", 1)[0]


def test_navigation_order_and_private_actions(app_module, client):
    from bs4 import BeautifulSoup

    def nav_labels(response):
        nav = BeautifulSoup(response.data, "html.parser").select_one('.navbar-nav')
        return [item.get_text(strip=True) for item in nav.select('a, button')], nav

    public_labels, public_nav = nav_labels(client.get('/'))
    assert public_labels == ['Company', 'Products', 'Journal', 'Support', 'Work with us↗']
    assert public_nav.select_one('a[aria-current="page"]')["href"] == "/"
    with app_module.app.app_context():
        create_user(app_module, role='admin')
    login(client)
    private_labels, private_nav = nav_labels(client.get('/'))
    assert private_labels == ['Company', 'Products', 'Journal', 'Support', 'Work with us↗', 'Admin', 'Log Out']
    assert private_nav.select_one('form[action="/logout"]')["method"] == "post"


def test_vocalframe_pages_link_to_live_app_store_listing(client):
    app_store_url = b"https://apps.apple.com/app/vocalframe-camera-coach/id6790227598"

    products_page = client.get("/products")
    vocalframe_page = client.get("/vocalframe")

    assert products_page.status_code == 200
    assert vocalframe_page.status_code == 200
    assert b'href="/go/vocalframe"' in products_page.data
    assert b'href="/go/vocalframe"' in vocalframe_page.data
    tracked_link = client.get("/go/vocalframe")
    assert tracked_link.status_code == 302
    assert tracked_link.location.encode() == app_store_url
    assert b"App Store" in products_page.data
    assert b'/static/img/vocalframe-app-icon-v205.png' in products_page.data
    assert b"Download on the App Store" in vocalframe_page.data
    assert b"Get launch updates" not in vocalframe_page.data
    assert b"In review" not in products_page.data


def test_products_use_real_app_icons(client):
    response = client.get("/products")

    assert response.status_code == 200
    assert b'/static/img/vocalframe-app-icon-v205.png' in response.data
    assert b'/static/img/getreep/getreep-app-icon-v205.png' in response.data
    assert b'class="fas fa-paw"' not in response.data
    assert b"OpenClaw" not in response.data
    assert b"Bookafriend" not in response.data


def test_retired_openclaw_routes_leave_the_public_site(client):
    response = client.get("/openclaw")

    assert response.status_code == 301
    assert response.location.endswith("/products")


def test_getreep_pages_link_to_live_app_store_listing(client):
    app_store_url = b"/go/getreep"
    products_page = client.get("/products")
    getreep_page = client.get("/getreep")

    assert products_page.status_code == 200
    assert getreep_page.status_code == 200
    assert b"Getreep" in products_page.data
    assert app_store_url in products_page.data
    assert app_store_url in getreep_page.data
    assert b"Available" in products_page.data
    assert b"In App Store review" not in products_page.data
    assert b"In App Store review" not in getreep_page.data
    assert b"Travel, all in one clear place" in getreep_page.data
    assert b"Download on the App Store" in getreep_page.data


def test_getreep_homepage_links_to_same_domain_privacy_policy(client):
    homepage = client.get("/getreep")
    policy = client.get("/getreep/privacy-policy")

    assert homepage.status_code == 200
    assert policy.status_code == 200
    assert b'href="/getreep/privacy-policy"' in homepage.data
    assert b"read-only mailbox access" in homepage.data
    assert b"Getreep Privacy Policy" in homepage.data
    assert b'href="https://www.apple.com/legal/internet-services/itunes/dev/stdeula/"' in homepage.data
    assert b"Terms of Use (Apple Standard EULA)" in homepage.data
    assert b"Google API Services User Data Policy" in policy.data
    assert b"Limited Use requirements" in policy.data
    assert b"Disconnect at Profile" in policy.data


def test_vocalframe_policy_is_public_and_linked_on_the_company_site(client):
    from bs4 import BeautifulSoup

    policy = client.get("/vocalframe/privacy")
    assert policy.status_code == 200
    page = BeautifulSoup(policy.data, "html.parser")
    assert page.h1.get_text() == "VocalFrame Privacy Policy"
    assert "OpenAI" in page.get_text()
    assert "RevenueCat" in page.get_text()
    assert "Supabase" in page.get_text()
    assert "AI service diagnostics" in page.get_text()
    assert "Technical logs are not sent to the website's aggregate analytics report" in page.get_text()
    assert page.select_one("#your-choices") is not None
    assert page.select_one('a[href="/contact"]') is not None
    for path in ("/privacy", "/vocalframe"):
        response = client.get(path)
        assert response.status_code == 200
        assert b'href="/vocalframe/privacy"' in response.data
        assert b"vocalframe-native.expo.app/privacy" not in response.data


def test_getreep_google_callback_relays_only_valid_grants(client, app_module, monkeypatch):
    state = 'g1_' + 'A' * 43
    calls = []

    def upstream(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(status_code=302, headers={'Location': 'waypoint://email-accounts'})

    monkeypatch.setattr(app_module.requests, 'get', upstream)
    path = '/getreep/oauth/google/callback'
    for query in ('', '?state=wrong&code=grant', f'?state={state}&code=grant&error=access_denied',
                  f'?state={state}&code=grant%0Ainjected'):
        assert client.get(path + query).status_code == 400
    assert calls == []

    granted = client.get(path + f'?state={state}&code=grant-code')
    assert granted.status_code == 302
    assert granted.headers['Location'] == 'waypoint://email-accounts'
    assert granted.headers['Cache-Control'] == 'no-store'
    assert granted.headers['Referrer-Policy'] == 'no-referrer'
    assert calls == [(app_module.GETREEP_GOOGLE_OAUTH_UPSTREAM,
                      {'params': {'state': state, 'code': 'grant-code'}, 'timeout': (3, 15), 'allow_redirects': False})]

    denied = client.get(path + f'?state={state}&error=access_denied')
    assert denied.status_code == 302
    assert calls[-1][1]['params'] == {'state': state, 'error': 'access_denied'}

    monkeypatch.setattr(app_module.requests, 'get', lambda *_args, **_kwargs: SimpleNamespace(status_code=200, headers={}))
    assert client.get(path + f'?state={state}&code=grant-code').status_code == 502


def test_sync_generated_content_posts_imports_repo_content(client, app_module, monkeypatch, tmp_path):
    content_path = tmp_path / "generated_posts.json"
    content_path.write_text(
        """
[
  {
    "slug": "2026-04-28-ai-news",
    "title": "AI News (2026-04-28)",
    "subtitle": "A useful update.",
    "date": "April 28, 2026",
    "img_url": "https://images.example.com/ai-news.jpg",
    "body": "<p>Recent AI news.</p>"
  }
]
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setattr(app_module, "CONTENT_POSTS_PATH", content_path)

    with app_module.app.app_context():
        imported_count = app_module.sync_generated_content_posts()
        second_import_count = app_module.sync_generated_content_posts()
        post = app_module.BlogPost.query.filter_by(title="AI News (2026-04-28)").first()
        author_email = post.author.email if post else None

    assert imported_count == 1
    assert second_import_count == 0
    assert post is not None
    assert author_email == "ayncode@gmail.com"


def test_deleted_generated_post_is_not_reimported(client, app_module, monkeypatch, tmp_path):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    content_path = tmp_path / "generated_posts.json"
    content_path.write_text(
        """
[
  {
    "slug": "2026-04-28-ai-news",
    "title": "AI News (2026-04-28)",
    "subtitle": "A useful update.",
    "date": "April 28, 2026",
    "img_url": "https://images.example.com/ai-news.jpg",
    "body": "<p>Recent AI news.</p>"
  }
]
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.setattr(app_module, "CONTENT_POSTS_PATH", content_path)

    with app_module.app.app_context():
        create_user(app_module, email="admin@example.com", name="Admin", role="admin")
        app_module.sync_generated_content_posts()
        post = app_module.BlogPost.query.filter_by(title="AI News (2026-04-28)").first()
        post_id = post.id

    client.post(
        "/admin",
        data={"email": "admin@example.com", "password": "password123", "login": "Log in"},
        follow_redirects=True,
    )
    response = client.get(f"/delete/{post_id}", follow_redirects=True)

    with app_module.app.app_context():
        app_module.sync_generated_content_posts()
        restored_post = app_module.BlogPost.query.filter_by(title="AI News (2026-04-28)").first()
        deleted_marker = app_module.DeletedGeneratedPost.query.filter_by(title="AI News (2026-04-28)").first()
        content_posts = app_module.load_generated_content_posts()

    assert response.status_code == 200
    assert restored_post is None
    assert deleted_marker is not None
    assert content_posts == []


def test_archive_reset_removes_only_listed_articles_and_prevents_restoration(client, app_module, monkeypatch, tmp_path):
    from models import Comment
    retired_path = tmp_path / "retired.json"
    retired_path.write_text(json.dumps([{"title": "Retired article", "slug": "old-article"}]), encoding="utf-8")
    content_path = tmp_path / "posts.json"
    content_path.write_text(json.dumps([{
        "title": "Retired article", "slug": "old-article", "subtitle": "Old content",
        "body": "<p>Old content.</p>", "img_url": "https://example.com/old.jpg", "date": "April 26, 2026",
    }]), encoding="utf-8")
    monkeypatch.setattr(app_module, "RETIRED_POSTS_PATH", retired_path)
    monkeypatch.setattr(app_module, "CONTENT_POSTS_PATH", content_path)
    with app_module.app.app_context():
        author = create_user(app_module)
        retired = create_post(app_module, author, title="Retired article")
        preserved = create_post(app_module, author, title="Future archive not in the reset list")
        old_id, preserved_id = retired.id, preserved.id
        app_module.db.session.add(Comment(text="Old comment", comment_author=author, parent_post=retired))
        app_module.db.session.commit()
        assert app_module.retire_generated_content_posts() == 1
        assert app_module.retire_generated_content_posts() == 0
        assert app_module.sync_generated_content_posts() == 0
        assert app_module.BlogPost.query.filter_by(title="Retired article").first() is None
        assert app_module.db.session.get(app_module.BlogPost, preserved_id) is not None
        assert Comment.query.count() == 0
        assert app_module.DeletedGeneratedPost.query.filter_by(title="Retired article").count() == 1
    assert client.get(f"/post/{old_id}").status_code == 404
    assert client.get(f"/post/{preserved_id}").status_code == 200


def test_empty_archive_explains_four_week_schedule(client):
    response = client.get("/archive")
    assert b"No archived articles yet" in response.data
    assert b"after four weeks" in response.data
    assert b"seven days" not in response.data


def test_remove_generated_post_from_github_commits_filtered_content(app_module, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_REPOSITORY", "techfiwitay-gif/Ay_python_app")
    monkeypatch.setenv("GITHUB_BRANCH", "main")
    posts = [
        {"slug": "keep-me", "title": "Keep Me"},
        {"slug": "delete-me", "title": "Delete Me"},
    ]
    get_payload = {
        "sha": "abc123",
        "content": base64.b64encode(json.dumps(posts).encode("utf-8")).decode("ascii"),
    }
    put_payloads = []

    class FakeResponse:
        def __init__(self, payload=None):
            self.payload = payload or {}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(self.payload).encode("utf-8")

    def fake_urlopen(request, timeout):
        if request.get_method() == "GET":
            return FakeResponse(get_payload)
        put_payloads.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse()

    monkeypatch.setattr(app_module, "urlopen", fake_urlopen)

    removed = app_module.remove_generated_post_from_github("delete-me", "Delete Me")

    assert removed is True
    assert put_payloads
    updated_posts = json.loads(base64.b64decode(put_payloads[0]["content"]).decode("utf-8"))
    assert updated_posts == [{"slug": "keep-me", "title": "Keep Me"}]
    assert put_payloads[0]["branch"] == "main"


def test_generated_cover_wraps_long_titles(client):
    response = client.get(
        "/generated-cover/founders/"
        "microsoft-s-ai-business-hits-37b-as-nadella-bets-on-agentic-computing.svg"
    )

    assert response.status_code == 200
    assert response.data.count(b"<tspan") >= 2
    assert b"font-size=\"52\"" in response.data or b"font-size=\"62\"" in response.data


def test_fallback_article_is_topic_specific(client, app_module):
    with app_module.app.app_context():
        _title, subtitle, body = app_module.generate_article(
            "Best AI Stocks to Buy in 2026: 10 Top Picks & How to Invest",
            "founders",
            "Focus on practical, real-world implementation steps, tradeoffs, and useful examples.",
            events=[
                {
                    "title": "Best AI Stocks to Buy in 2026: 10 Top Picks & How to Invest - The Motley Fool",
                    "link": "https://example.com/ai-stocks",
                    "published": "Thu, 07 May 2026 15:14:00 GMT",
                    "source": "The Motley Fool",
                }
            ],
        )

    assert "stock recommendation" in body
    assert "Source context" in body
    assert "This article focuses on Focus" not in body
    assert "Start with the problem" not in body
    assert "workflow instead of a vague idea" not in body
    assert "capital are moving" in subtitle


def test_researched_article_uses_source_specific_context(client, app_module):
    with app_module.app.app_context():
        _title, subtitle, body = app_module.generate_article(
            "How China’s AI race is transforming Alibaba’s business model",
            "founders",
            "",
            events=[
                {
                    "title": "How China’s AI race is transforming Alibaba’s business model - Example News",
                    "link": "https://example.com/alibaba-ai",
                    "published": "Thu, 14 May 2026 06:55:11 GMT",
                    "source": "Example News",
                    "research": (
                        "Alibaba is changing how it sells cloud services and AI products as China’s AI competition intensifies. "
                        "The report says the company is tying model capability, enterprise demand, and commerce infrastructure more tightly together."
                    ),
                }
            ],
        )

    assert "Alibaba" in body
    assert "China" in body
    assert "Source context" in body
    assert "How to test it" in body
    assert "How to communicate it" in body
    assert "AI trust is becoming product infrastructure" not in body
    assert "latest AI oversight headline" not in subtitle


def test_journal_search_filters_posts(client, app_module):
    with app_module.app.app_context():
        author = create_user(app_module)
        create_post(app_module, author, title="Flask Search")
        create_post(app_module, author, title="Deployment Notes", body="<p>Shipping notes.</p>")

    response = client.get("/journal?q=search")

    assert response.status_code == 200
    assert b"Search results for" in response.data
    assert b"Flask Search" in response.data
    assert b"Deployment Notes" not in response.data
    assert b"min read" in response.data
    assert b"comments" not in response.data


def test_public_account_routes_are_unavailable(client):
    for path in ("/login", "/register", "/account", "/resend-verification", "/admin/users"):
        assert client.get(path).status_code == 404


def test_forgot_password_without_smtp_credentials_does_not_crash(client, app_module):
    with app_module.app.app_context():
        create_user(app_module, email="admin@example.com", role="admin")

    response = client.post(
        "/admin/forgot-password",
        data={"email": "admin@example.com", "submit": "Send Reset Link"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"belongs to the administrator" in response.data


def test_forgot_password_with_bad_smtp_credentials_does_not_crash(client, app_module, monkeypatch):
    class FailingSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, *_args):
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    with app_module.app.app_context():
        create_user(app_module, email="admin@example.com", role="admin")

    monkeypatch.setenv("GMAIL_PASSWORD", "bad-password")
    monkeypatch.setattr(app_module, "SMTP", FailingSMTP)

    response = client.post(
        "/admin/forgot-password",
        data={"email": "admin@example.com", "submit": "Send Reset Link"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"belongs to the administrator" in response.data


def test_reset_password_updates_password(client, app_module):
    with app_module.app.app_context():
        create_user(app_module, email="admin@example.com", password="oldpassword123", role="admin")
        user = app_module.Users.query.filter_by(email="admin@example.com").first()
        token = app_module.generate_password_reset_token(user)

    response = client.post(
        f"/admin/reset-password/{token}",
        data={
            "password": "newpassword123",
            "confirm_password": "newpassword123",
            "submit": "Update Password",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Password updated" in response.data

    login_response = client.post(
        "/admin",
        data={"email": "admin@example.com", "password": "newpassword123", "login": "Log in"},
        follow_redirects=True,
    )

    assert login_response.status_code == 200
    assert b"Journal publishing" in login_response.data


def test_post_is_read_only_and_has_no_social_controls(client, app_module):
    with app_module.app.app_context():
        author = create_user(app_module)
        post = create_post(app_module, author)
        post_id = post.id

    response = client.get(f"/post/{post_id}")
    post_response = client.post(f"/post/{post_id}", data={"body": "No comments"})
    reaction_response = client.post(f"/post/{post_id}/react/like")

    assert response.status_code == 200
    assert b"09:15 AM" in response.data
    assert post_response.status_code == 405
    assert reaction_response.status_code == 404
    for label in (b"Reader feedback", b"Discussion", b"Likes", b"Upvotes", b"Downvotes", b"views"):
        assert label not in response.data


def test_admin_routes_are_protected(client, app_module):
    with app_module.app.app_context():
        create_user(app_module, email="admin@example.com", name="Admin")
        create_user(app_module, email="reader@example.com", name="Reader")

    login_response = client.post(
        "/admin",
        data={"email": "reader@example.com", "password": "password123", "login": "Log in"},
        follow_redirects=True,
    )
    response = client.get("/new-post")

    assert b"Sign-in could not be completed" in login_response.data
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin?next=%2Fnew-post")


def test_configured_admin_email_can_access_admin_routes(client, app_module, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")

    with app_module.app.app_context():
        create_user(app_module, email="reader@example.com", name="Reader")
        admin = create_user(app_module, email="admin@example.com", name="Admin", role="admin")
        admin_id = admin.id

    assert admin_id != 1

    client.post(
        "/admin",
        data={"email": "admin@example.com", "password": "password123", "login": "Log in"},
        follow_redirects=True,
    )
    response = client.get("/new-post")

    assert response.status_code == 200
    assert b"Blog Post Title" in response.data


def test_admin_sees_delete_button_on_post_page(client, app_module, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")

    with app_module.app.app_context():
        admin = create_user(app_module, email="admin@example.com", name="Admin", role="admin")
        post = create_post(app_module, admin)
        post_id = post.id

    client.post(
        "/admin",
        data={"email": "admin@example.com", "password": "password123", "login": "Log in"},
        follow_redirects=True,
    )
    response = client.get(f"/post/{post_id}")

    assert response.status_code == 200
    assert b"Delete post" in response.data
    assert f"/delete/{post_id}".encode() in response.data


def test_admin_workspace_renders_compact_article_rows(client, app_module):
    from bs4 import BeautifulSoup

    with app_module.app.app_context():
        admin = create_user(app_module, role="admin")
        first = create_post(app_module, admin, title='A "quoted" article', subtitle="Useful details")
        second = create_post(app_module, admin, title="Article without an image")
        second.img_url = ""
        app_module.db.session.commit()
        ids = {first.title: first.id, second.title: second.id}

    login(client)
    response = client.get("/admin")
    soup = BeautifulSoup(response.data, "html.parser")
    rows = soup.select(".publishing-row")
    assert response.status_code == 200
    assert len(rows) == 2
    assert not soup.select(".post-card, .post-grid")
    assert soup.select_one(".publishing-count").text == "2"
    assert soup.select_one("#publishing-search")["type"] == "search"
    assert len(soup.select(".publishing-thumbnail img")) == 1
    assert soup.select_one(".publishing-thumbnail .fa-file-alt")
    for row in rows:
        post_id = ids[row.h3.text]
        assert len(row.select(".publishing-action")) == 3
        assert row.select_one(".publishing-action--delete")["href"] == f"/delete/{post_id}"
        assert row.select_one(".publishing-action--delete")["data-delete-title"] == row.h3.text
        assert row.select_one(".publishing-actions")["aria-label"]
    toggle = soup.select_one(".workspace-menu-toggle")
    assert toggle["aria-expanded"] == "false"
    assert soup.find(id=toggle["aria-controls"])
    assert soup.select_one('script[src="/static/js/admin-workspace.js"]')


def test_admin_workspace_empty_and_public_navigation(client, app_module):
    from bs4 import BeautifulSoup

    with app_module.app.app_context():
        create_user(app_module, role="admin")
    login(client)
    page = client.get("/admin")
    assert b"No articles yet" in page.data
    assert b'publishing-search' not in page.data
    assert b'publishing-row' not in page.data
    public_page = BeautifulSoup(client.get("/products").data, "html.parser")
    assert not public_page.select(".workspace-menu-toggle, .navbar--workspace")
    assert len(public_page.select(".navbar-nav .nav-item")) == 7


def test_logged_out_admin_does_not_expose_workspace(client):
    page = client.get("/admin")
    assert b"Administrator login" in page.data
    assert b'publishing-toolbar' not in page.data
    assert b'admin-workspace.js' not in page.data


def test_ensure_admin_user_repairs_existing_automation_account(app_module, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "ayncode@gmail.com")
    monkeypatch.setenv("ADMIN_NAME", "Ayotunde Oyeniyi")
    monkeypatch.setenv("ADMIN_PASSWORD", "new-admin-password")

    with app_module.app.app_context():
        create_user(app_module, email="ayncode@gmail.com", name="Old Bot", password="old-password")
        app_module.ensure_admin_user()
        user = app_module.Users.query.filter_by(email="ayncode@gmail.com").first()

    assert user.name == "Ayotunde Oyeniyi"
    assert app_module.check_password_hash(user.password, "new-admin-password")
    assert user.role == "admin"
    assert user.email_verified is True


def test_email_verification_is_not_exposed(client):
    assert client.get("/verify-email/unused-token").status_code == 404


def test_password_reset_token_is_single_use(client, app_module):
    with app_module.app.app_context():
        user = create_user(app_module, email="admin@example.com", role="admin")
        token = app_module.generate_password_reset_token(user)

    response = client.post(
        f"/admin/reset-password/{token}",
        data={
            "password": "newpassword123",
            "confirm_password": "newpassword123",
            "submit": "Update Password",
        },
        follow_redirects=True,
    )
    reused_response = client.get(f"/admin/reset-password/{token}", follow_redirects=True)

    assert response.status_code == 200
    assert b"Password updated" in response.data
    assert b"invalid or expired" in reused_response.data


def test_login_is_throttled_after_repeated_failures(client, app_module):
    with app_module.app.app_context():
        create_user(app_module, email="admin@example.com", role="admin")

    for _ in range(app_module.LOGIN_EMAIL_LIMIT):
        client.post(
            "/admin",
            data={"email": "admin@example.com", "password": "wrong-password", "login": "Log in"},
        )

    response = client.post(
        "/admin",
        data={"email": "admin@example.com", "password": "password123", "login": "Log in"},
    )

    assert response.status_code == 429
    assert b"temporarily unavailable" in response.data


def test_public_user_cannot_log_in_or_delete_an_account(client, app_module):
    with app_module.app.app_context():
        create_user(app_module, email="reader-delete@example.com", name="Reader")

    login_response = client.post(
        "/admin",
        data={"email": "reader-delete@example.com", "password": "password123", "login": "Log in"},
        follow_redirects=True,
    )
    account_response = client.post("/account")

    assert b"Sign-in could not be completed" in login_response.data
    assert account_response.status_code == 404


def test_contact_without_smtp_credentials_does_not_crash(client):
    response = client.post(
        "/contact",
        data={
            "name": "Visitor",
            "email": "visitor@example.com",
            "phone": "555-1212",
            "message": "Hello",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Contact service is temporarily unavailable" in response.data


def test_contact_with_bad_smtp_credentials_does_not_crash(client, app_module, monkeypatch):
    class FailingSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, *_args):
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    monkeypatch.setenv("GMAIL_EMAIL", "ayncode@gmail.com")
    monkeypatch.setenv("GMAIL_PASSWORD", "bad-password")
    monkeypatch.setattr(app_module, "SMTP", FailingSMTP)

    response = client.post(
        "/contact",
        data={
            "name": "Visitor",
            "email": "visitor@example.com",
            "phone": "555-1212",
            "message": "Hello",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Contact service is temporarily unavailable" in response.data


def test_business_inquiry(client, app_module, monkeypatch):
    from unittest.mock import MagicMock
    smtp = MagicMock()
    monkeypatch.setattr(app_module, "SMTP", smtp)
    url = "/work-with-us"
    assert client.get(url).status_code == 200
    data = dict(name="Renée", topic="Partnership", message="Let’s collaborate.", email="invalid")
    assert b"Invalid email" in client.post(url, data=data).data
    data["email"] = "hello@example.com"
    assert client.post(url, data=data).status_code == 503
    smtp.assert_not_called()
    monkeypatch.setenv("GMAIL_PASSWORD", "testing")
    monkeypatch.setenv("CONTACT_EMAIL", "studio@example.com")
    response = client.post(url, data=data, follow_redirects=True)
    assert b"We received your inquiry" in response.data
    mail = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
    assert mail["To"] == "studio@example.com"
    assert mail["Reply-To"] == data["email"]
    assert data["message"] in mail.get_content()
    app_module.app.config["WTF_CSRF_ENABLED"] = True
    assert b"expired" in client.post(url, data=data).data
    smtp.assert_called_once()
