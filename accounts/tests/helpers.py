from accounts.google_workspace import ADMIN_AUTH_SESSION_KEY, ADMIN_AUTH_SESSION_VALUE


def force_google_workspace_admin(client, user):
    """Set up the session shape produced after successful Google OIDC login."""
    client.force_login(user)
    session = client.session
    session[ADMIN_AUTH_SESSION_KEY] = ADMIN_AUTH_SESSION_VALUE
    session.save()
