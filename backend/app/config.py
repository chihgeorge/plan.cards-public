from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite:////data/cards.db"
    secret_key: str = "change-this-secret-key-in-production"
    card_templates_dir: str = "/card_templates"
    # A Fernet key. Set it where there is no /data volume to keep the key file
    # on (a serverless host); otherwise the file at /data/.encryption_key is used.
    encryption_key: str = ""
    # Set on a host with no reverse proxy in front (Vercel): every request must
    # then carry this value in X-Proxy-Secret, which only the frontend's proxy
    # knows. deploy/Caddyfile does the same check for the VM deployment.
    proxy_secret: str = ""
    # false on an instance other people use: nobody's card numbers are stored,
    # and the Card details pages disappear.
    card_vault_enabled: bool = True
    # Plaid bank sync. Off unless all three are set (PLAID_ENV: sandbox or
    # production), and always off in open auth mode. See services/plaid_service.py.
    plaid_client_id: str = ""
    plaid_secret: str = ""
    plaid_env: str = ""
    # Bearer value the daily GET /api/cron/plaid-sync must carry. Unset, the
    # route answers 404. Vercel Cron sends it from the CRON_SECRET variable.
    cron_secret: str = ""
    # OAuth mode: when set, the first account (which becomes the admin) must be
    # this provider-verified email. Unset, whoever signs in first is the admin.
    owner_email: str = ""
    # When set, the setup wizard only completes for someone who types this
    # value. Without it, whoever opens a new instance first can configure it.
    setup_token: str = ""
    # Claude connector at /api/mcp (personal tokens). Off unless true, and always
    # off in open auth mode. See app/mcp_server.py.
    mcp_enabled: bool = False
    # The site's public origin, e.g. https://cards.example.com. Optional: OAuth
    # discovery otherwise uses the forwarded Host the request came in on.
    public_url: str = ""
    access_token_expire_minutes: int = 1440  # 24 hours
    # Empty by default: the frontend proxies /api/* same-origin, so the browser
    # never issues a cross-origin request and no CORS headers are needed. The
    # previous "*" default reflected ANY origin back with allow_credentials=True,
    # which disables the browser's same-origin protection entirely — and in
    # `open` mode the API needs no credentials at all, so any web page the user
    # visited could read their whole card database. Set this only if you point a
    # browser directly at the backend (NEXT_PUBLIC_API_URL).
    allowed_origins: str = ""
    template_reload_interval: int = 30  # seconds, 0 to disable

    model_config = {"env_prefix": "", "case_sensitive": False}


settings = Settings()

# OAuth state time-to-live in seconds (used for state creation, validation, and cleanup)
OAUTH_STATE_TTL = 600
