def test_calendar_page_route_renders_calendar_template(client):
    for path in ("/kalender", "/kalender.html"):
        response = client.get(path)

        assert response.status_code == 200
        assert b'<main id="app">' in response.data
        assert (
            b'<script type="py" src="static/py/kalender.py"></script>' in response.data
        )
