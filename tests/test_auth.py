from conftest import login


def test_dashboard_redirects_when_logged_out(client):
    response = client.get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_register_creates_member_and_logs_in(client):
    response = client.post("/register", data={
        "name": "Fatima Noor", "email": "fatima@example.com",
        "password": "password123"}, follow_redirects=True)
    assert response.status_code == 200
    assert b"Fatima Noor" in response.data


def test_register_rejects_short_password(client):
    response = client.post("/register", data={
        "name": "Fatima Noor", "email": "fatima@example.com",
        "password": "short"}, follow_redirects=True)
    assert b"at least 8 characters" in response.data


def test_register_rejects_duplicate_email(client, member):
    response = client.post("/register", data={
        "name": "Copy Cat", "email": "ayesha@example.com",
        "password": "password123"}, follow_redirects=True)
    assert b"already registered" in response.data


def test_login_with_wrong_password_fails(client, member):
    response = login(client, "ayesha@example.com", "wrong-password")
    assert b"incorrect" in response.data


def test_login_and_logout(member_client):
    assert member_client.get("/").status_code == 200
    member_client.post("/logout")
    assert member_client.get("/").status_code == 302


def test_member_cannot_open_room_admin_pages(member_client, room):
    assert member_client.get("/rooms/new").status_code == 403
    assert member_client.get(f"/rooms/{room}/edit").status_code == 403


def test_admin_can_open_room_admin_pages(admin_client, room):
    assert admin_client.get("/rooms/new").status_code == 200
    assert admin_client.get(f"/rooms/{room}/edit").status_code == 200


def test_password_is_hashed(app, member):
    from app.models import User, db
    with app.app_context():
        user = db.session.get(User, member)
        assert user.password_hash != "member12345"
        assert user.check_password("member12345")
        assert not user.check_password("nope")


def test_csrf_blocks_post_without_token(app, member):
    app.config["CSRF_ENABLED"] = True
    client = app.test_client()
    response = client.post("/login", data={
        "email": "ayesha@example.com", "password": "member12345"})
    assert response.status_code == 400


def test_favicon_is_served(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert b"<svg" in response.data


def test_unknown_page_is_404(member_client):
    assert member_client.get("/no-such-page").status_code == 404
