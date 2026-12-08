"""Create two optional local demo holders and save their credentials privately."""

import json
import secrets
from pathlib import Path

import httpx


def main():
    home = Path("data/banking")
    path = home / "demo-logins.json"
    with httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False) as c:
        response = c.post(
            "/v1/login",
            json={
                "name": "admin",
                "password": (home / "admin-password.txt").read_text().strip(),
            },
        )
        response.raise_for_status()
        admin = {"Authorization": "Bearer " + response.json()["token"]}
        creds = json.loads(path.read_text()) if path.exists() else {}
        for name in ("juniper-alice", "juniper-bob"):
            if name not in creds:
                creds[name] = {"password": secrets.token_urlsafe(16)}
                path.write_text(json.dumps(creds, indent=2))
            body = dict(name=name, password=creds[name]["password"])
            r = c.post("/v1/login", json=body)
            if r.status_code == 401:
                c.post("/v1/accounts", headers=admin, json=body).raise_for_status()
                r = c.post("/v1/login", json=body)
            r.raise_for_status()
            creds[name]["account_id"] = r.json()["account"]["id"]
            path.write_text(json.dumps(creds, indent=2))
    print(
        "Demo holders ready. Credentials and recipient IDs are in data/banking/demo-logins.json."
    )


if __name__ == "__main__":
    main()
