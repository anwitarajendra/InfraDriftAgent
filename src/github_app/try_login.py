"""Manual check: log in as the GitHub App and print when the token expires."""

from dotenv import load_dotenv

from github_app.auth import get_installation_token

if __name__ == "__main__":
    load_dotenv()
    token = get_installation_token("anwitarajendra/infra-drift-demo")
    print(f"Logged in. Token expires at {token.expires_at} (token itself not shown).")
