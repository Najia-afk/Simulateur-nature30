"""Demo-only account switcher: the people behind the fictitious Keycloak accounts.

Switching obtains a real token for the chosen account, so the API enforces that account's
permissions exactly as it would after a normal login. Nothing here fakes a role.
"""
import os

# username, displayed name, role label, environment variable holding the demo password
PERSONAS = (
    ("finance", "Sébastien Corboz", "Finance", "DEMO_PASSWORD_FINANCE"),
    ("hr", "Stéphane Rapin", "Ressources humaines", "DEMO_PASSWORD_HR"),
    ("manager-finance", "Isabelle Rochat", "Responsable · Finance", "DEMO_PASSWORD_MANAGER"),
    ("manager-rh", "Valérie Girardet", "Responsable · RH", "DEMO_PASSWORD_MANAGER"),
    ("manager-it", "Philippe Gindroz", "Responsable · IT", "DEMO_PASSWORD_MANAGER"),
)


def demo_enabled():
    return os.environ.get("DEMO_MODE", "").strip().lower() == "true"


def available():
    if not demo_enabled():
        return []
    return [{"username": u, "name": n, "role": r} for u, n, r, env in PERSONAS if os.environ.get(env)]


def password(username):
    if not demo_enabled():
        return None
    for candidate, _name, _role, env in PERSONAS:
        if candidate == username:
            return os.environ.get(env) or None
    return None
