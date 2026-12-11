"""End-to-end check through the public URL, run inside the stack:

    docker compose --profile test run --rm smoke                       # read-only
    docker compose --profile test run --rm -e SMOKE_WORKFLOW=1 smoke    # also creates and publishes a scenario

The workflow mode writes demo data (one scenario, one publication): use it on a throwaway stack.
"""
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests

HOST = os.environ["PUBLIC_HOST"]
ORIGIN = "https://" + HOST
START = os.environ.get("DEMO_START", "2027-01")
WORKFLOW = os.environ.get("SMOKE_WORKFLOW") == "1"
DEMO = os.environ.get("DEMO_MODE") == "true"
USERS = {
    "finance": os.environ["DEMO_PASSWORD_FINANCE"],
    "hr": os.environ["DEMO_PASSWORD_HR"],
    "manager-finance": os.environ["DEMO_PASSWORD_MANAGER"],
    "manager-rh": os.environ["DEMO_PASSWORD_MANAGER"],
    "manager-it": os.environ["DEMO_PASSWORD_MANAGER"],
}
if DEMO:
    USERS["admin"] = os.environ["DEMO_PASSWORD_ADMIN"]
failures = []


def check(ok, label):
    print(("ok    " if ok else "FAIL  ") + label)
    if not ok:
        failures.append(label)


class Forms(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms, self.current = [], None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = {"id": attrs.get("id"), "action": attrs.get("action", ""), "inputs": {}}
            self.forms.append(self.current)
        elif tag == "input" and self.current is not None and attrs.get("name") \
                and attrs.get("type") not in ("radio", "checkbox"):
            self.current["inputs"][attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


def forms(response):
    parser = Forms()
    parser.feed(response.text)
    return parser.forms


def form_for(response, fragment):
    matches = [f for f in forms(response) if fragment in f["action"] or f["id"] == fragment]
    # Prefer the state-changing form (carries a CSRF token) over GET selectors on the same URL.
    return next((f for f in matches if "csrf_token" in f["inputs"]), matches[0] if matches else None)


def on_origin(url):
    return urlparse(url).hostname == HOST


def session_for(name):
    s = requests.Session()
    s.headers["Referer"] = ORIGIN + "/"
    r = s.get(ORIGIN + "/login", timeout=15)
    form = form_for(r, "/login")
    r = s.post(urljoin(r.url, form["action"]), data=form["inputs"], timeout=20)
    login = form_for(r, "kc-form-login")
    if login is None or not on_origin(r.url):
        return s, None
    data = dict(login["inputs"], username=name, password=USERS[name])
    r = s.post(urljoin(r.url, login["action"]), data=data, timeout=20)
    return s, r


def public_checks():
    r = requests.get(ORIGIN + "/health", timeout=10)
    check(r.status_code == 200 and r.json() == {"status": "ok"}, "front /health")
    check("max-age" in r.headers.get("Strict-Transport-Security", ""), "HSTS header")
    check("default-src 'self'" in r.headers.get("Content-Security-Policy", ""), "CSP header")
    r = requests.get("http://" + HOST + "/", allow_redirects=False, timeout=10)
    check(r.status_code in (301, 302, 307, 308) and r.headers.get("Location", "").startswith("https://"),
          "HTTP redirects to HTTPS")
    r = requests.get(ORIGIN + "/scenarios", timeout=10)
    check(urlparse(r.url).path == "/login", "anonymous user is sent to /login")
    r = requests.get(ORIGIN + "/api/v1/departments", timeout=10)
    check(r.status_code == 404, "API is not exposed publicly")
    r = requests.get(ORIGIN + "/iam/realms/nature30/.well-known/openid-configuration", timeout=10)
    check(r.status_code == 200 and r.json()["issuer"] == ORIGIN + "/iam/realms/nature30", "OIDC issuer matches public URL")
    for asset in ("style.css", "app.js", "htmx.min.js"):
        r = requests.get(f"{ORIGIN}/static/{asset}", timeout=10)
        check(r.status_code == 200 and len(r.content) > 500, f"static asset {asset}")


def user_checks():
    sessions = {}
    for name in USERS:
        s, r = session_for(name)
        landing = "/roles" if name == "admin" else "/"
        ok = r is not None and r.status_code == 200 and urlparse(r.url).path == landing and "Helvetia Horizon" in r.text
        check(ok, f"login as {name}")
        if ok:
            sessions[name] = s
    if "manager-finance" in sessions:
        s = sessions["manager-finance"]
        home = s.get(ORIGIN + "/?department_id=1", timeout=20)
        check(home.status_code == 200, "manager sees own department")
        check('href="/reconciliations"' not in home.text and "Isabelle Rochat" in home.text,
              "manager menu hides Publication and shows the person's name")
        check(s.get(ORIGIN + "/?department_id=2", timeout=20).status_code == 403, "manager denied another department")
        check(s.get(ORIGIN + "/scenarios", timeout=20).status_code == 200, "manager lists scenarios")
        check(s.get(ORIGIN + "/reconciliations", timeout=20).status_code == 403, "manager cannot open Publication")
        staff = s.get(ORIGIN + "/effectifs", timeout=20)
        check(staff.status_code == 200 and "N30-0101" in staff.text and "Salaire annuel" in staff.text,
              "manager sees the roster with pay of the own department")
        check(s.get(ORIGIN + "/effectifs?department_id=2", timeout=20).status_code == 403,
              "manager denied another department roster")
        roles = s.get(ORIGIN + "/roles", timeout=20)
        check(roles.status_code == 200 and "Responsable de département" in roles.text, "roles page renders")
        forged = s.post(ORIGIN + "/demo/switch", data={"csrf_token": csrf_of(roles), "persona": "finance"}, timeout=20)
        check(forged.status_code in (403, 404, 400), f"non-admin cannot switch accounts (HTTP {forged.status_code})")
    if "hr" in sessions:
        r = sessions["hr"].get(ORIGIN + "/?department_id=3", timeout=20)
        check(r.status_code == 200, "HR reads any department")
        staff = sessions["hr"].get(ORIGIN + "/effectifs?department_id=2", timeout=20)
        check(staff.status_code == 200 and "N30-0201" in staff.text and "Salaire annuel" in staff.text,
              "HR sees the RH roster with salaries")
        history = sessions["hr"].get(ORIGIN + "/publications", timeout=20)
        check(history.status_code == 200 and "Historique des publications" in history.text,
              "HR reads the publication history")
    if "finance" in sessions:
        s = sessions["finance"]
        check(s.get(ORIGIN + "/?department_id=2", timeout=20).status_code == 200, "finance reads any department")
        check(s.get(ORIGIN + "/reconciliations", timeout=20).status_code == 200, "finance opens reconciliation")
    if "admin" in sessions:
        admin_checks(sessions["admin"])
    return sessions


def csrf_of(response):
    form = next((f for f in forms(response) if "csrf_token" in f["inputs"]), None)
    return form["inputs"]["csrf_token"] if form else ""


def admin_checks(s):
    page = s.get(ORIGIN + "/roles", timeout=20)
    check("Voir en tant que" in page.text and "Administrateur de la démo" in page.text, "admin sees the account switcher")
    check(s.get(ORIGIN + "/scenarios", timeout=20).status_code == 403, "admin has no access to business data")
    switch = form_for(page, "/demo/switch")
    r = s.post(ORIGIN + "/demo/switch", data=dict(switch["inputs"], persona="manager-finance"), timeout=30)
    check(r.status_code == 200 and "Mode démo" in r.text and "Isabelle Rochat" in r.text,
          f"admin switches to the Finance manager (HTTP {r.status_code})")
    check(s.get(ORIGIN + "/reconciliations", timeout=20).status_code == 403, "simulated manager is refused Publication")
    check(s.get(ORIGIN + "/?department_id=1", timeout=20).status_code == 200, "simulated manager reads own department")
    r = s.post(ORIGIN + "/demo/switch", data={"csrf_token": csrf_of(r), "persona": "finance"}, timeout=30)
    check(r.status_code == 200 and "Sébastien Corboz" in r.text, "switch directly to another account")
    check(s.get(ORIGIN + "/reconciliations", timeout=20).status_code == 200, "simulated Finance may publish")
    r = s.post(ORIGIN + "/demo/reset", data={"csrf_token": csrf_of(r)}, timeout=30)
    check(r.status_code == 200 and "Mode démo" not in r.text and "Admin" in r.text, "admin returns to own account")


def create_scenario(s, department_id, **fields):
    r = s.get(ORIGIN + f"/scenarios/new?department_id={department_id}", timeout=20)
    form = form_for(r, "/scenarios/new")
    r = s.post(ORIGIN + "/scenarios/new", data=dict(form["inputs"], department_id=str(department_id), **fields),
               allow_redirects=False, timeout=20)
    match = re.search(r"/scenarios/(\d+)/preview", r.headers.get("Location", ""))
    return (match.group(1) if match else None), r


def submit_scenario(s, sid):
    form = form_for(s.get(ORIGIN + "/scenarios", timeout=20), f"/scenarios/{sid}/submit")
    return s.post(ORIGIN + f"/scenarios/{sid}/submit", data=dict(form["inputs"], confirm="yes"), timeout=20)


def decide_scenario(s, sid, decision, reason):
    form = form_for(s.get(ORIGIN + "/scenarios", timeout=20), f"/scenarios/{sid}/decision")
    return s.post(ORIGIN + f"/scenarios/{sid}/decision",
                  data=dict(form["inputs"], decision=decision, reason=reason, confirm="yes"), timeout=20)


def publish_scenarios(s, ids):
    """Drive the real Finance flow: select across pages, preview the composition, then confirm."""
    page = s.get(ORIGIN + "/reconciliations", timeout=20)
    if ids:
        form = form_for(page, "/reconciliations/stack")
        selection = {k: v for k, v in form["inputs"].items() if k in ("csrf_token", "offset")}
        r = s.post(ORIGIN + "/reconciliations/stack", data=dict(selection, scenario_id=list(ids)), timeout=20)
        if r.status_code != 200:
            return r
        page = r
    form = form_for(page, "/reconciliations/prepare")
    data = {k: v for k, v in form["inputs"].items() if k in ("csrf_token", "offset")}
    data["mode"] = "scenarios" if ids else "base"
    r = s.post(ORIGIN + "/reconciliations/prepare", data=data, timeout=20)
    if r.status_code != 200:
        return r
    form = form_for(r, "/reconciliations/confirm")
    confirmation = {k: v for k, v in form["inputs"].items() if k in ("csrf_token", "confirmation_id")}
    return s.post(ORIGIN + "/reconciliations/confirm", data=dict(confirmation, confirm="yes"), timeout=30)


def workflow(sessions):
    manager, finance = sessions["manager-finance"], sessions["finance"]
    sid, r = create_scenario(manager, 1, kind="recruitment", target="team:11", name="Test de bout en bout",
                             reason="Vérification automatique", start_date=START + "-10",
                             end_date=START + "-28", monthly_salary="5000.00", etp="1.00")
    check(r.status_code == 302 and sid is not None, f"manager creates a draft scenario (HTTP {r.status_code})")
    if not sid:
        print(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))[:400])
        return
    r = manager.get(ORIGIN + f"/scenarios/{sid}/preview?department_id=1", timeout=20)
    check(r.status_code == 200, "draft preview renders")
    check(submit_scenario(manager, sid).status_code == 200, "manager submits the scenario")
    check(decide_scenario(finance, sid, "approve", "OK").status_code == 200, "finance approves the scenario")
    check(publish_scenarios(finance, [sid]).status_code == 200, "finance publishes the projection")
    r = finance.get(ORIGIN + "/?department_id=1", timeout=20)
    check(r.status_code == 200, "dashboard renders the published projection")


def main():
    public_checks()
    sessions = user_checks()
    if WORKFLOW and {"manager-finance", "finance"} <= set(sessions):
        workflow(sessions)
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
