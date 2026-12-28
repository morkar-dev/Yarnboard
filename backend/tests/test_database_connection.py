"""The database closes idle connections: that mustn't fail a request."""

from app.extensions import db


def _drop_pooled_connections():
    """Close the pool's idle connections behind SQLAlchemy's back, like Neon
    does when it suspends the database."""
    dropped = 0
    held = []
    while db.engine.pool.checkedin():
        connection = db.engine.raw_connection()
        connection.driver_connection.close()
        held.append(connection)
        dropped += 1
    for connection in held:
        # Back to the pool as is, without the rollback that would notice.
        connection._connection_record.checkin()
    return dropped


def test_a_connection_closed_while_idle_does_not_fail_the_next_request(client):
    db.session.remove()
    assert _drop_pooled_connections() > 0

    assert client.get("/api/patterns/library").status_code == 200
