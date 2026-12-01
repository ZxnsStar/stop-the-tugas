from app import create_app


def test_reminder_page_renders_template():
    client = create_app({"TESTING": True}).test_client()

    response = client.get("/pengingat")

    assert response.status_code == 200
    assert b"<title>Pengingat - Stop The Tugas</title>" in response.data


def test_root_redirects_to_reminder_page():
    client = create_app({"TESTING": True}).test_client()

    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == "/pengingat"
