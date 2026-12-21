"""SECTACTICS - central configuration.

Everything tunable lives here. Secrets (payment keys, API keys) are read from
environment variables only and are never stored in code or in the dataset.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT = "SECTACTICS"
TAGLINE = "Data briefings and risk intelligence"
VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WORKSPACE = Path(os.environ.get("SECTACTICS_WORKSPACE", BASE_DIR / "workspace"))
MAX_UPLOAD_MB = int(os.environ.get("SECTACTICS_MAX_UPLOAD_MB", "50"))
UPLOADS_PER_10_MIN = int(os.environ.get("SECTACTICS_UPLOADS_PER_10_MIN", "10"))   # per client address

# --------------------------------------------------------------------------
# Risk model (ISO 31000-style 5x5 matrix). All values are defaults that should
# be calibrated with the client's own risk appetite before formal use.
# --------------------------------------------------------------------------
SEVERITY_SCORE = {
    "informational": 1, "info": 1, "negligible": 1,
    "low": 2, "minor": 2,
    "medium": 3, "moderate": 3,
    "high": 4, "major": 4,
    "critical": 5, "severe": 5, "catastrophic": 5,
}
SEVERITY_LABEL = {1: "Informational", 2: "Low", 3: "Medium", 4: "High", 5: "Critical"}

LIKELIHOOD_LABEL = {1: "Rare", 2: "Unlikely", 3: "Possible", 4: "Likely", 5: "Almost certain"}
IMPACT_LABEL = {1: "Insignificant", 2: "Minor", 3: "Moderate", 4: "Major", 5: "Severe"}

# Annualised incident frequency for one (site, category) pair -> likelihood score.
LIKELIHOOD_BANDS = [(36, 5), (18, 4), (6, 3), (2, 2), (0, 1)]

# Financial loss (INR) thresholds -> impact score 1..5 (upper bounds of 1..4).
FIN_IMPACT_BANDS = [50_000, 500_000, 2_500_000, 10_000_000]
RECORDS_IMPACT_BANDS = [100, 1_000, 10_000, 100_000]
DOWNTIME_IMPACT_BANDS_H = [1, 4, 24, 72]

# Controls are assumed to cut inherent risk by at most this fraction.
CONTROL_MAX_REDUCTION = 0.5

# Residual score (1..25) -> rating.
RATING_BANDS = [(17, "Critical"), (10, "High"), (5, "Medium"), (0, "Low")]
# Composite risk index (0..100) -> rating.
INDEX_BANDS = [(55, "Critical"), (40, "High"), (25, "Medium"), (0, "Low")]

# Response targets (hours from report to resolution).
SLA_HOURS = {"P1": 24, "P2": 72, "P3": 168, "P4": 336}

# Composite index weights (sum to 1).
INDEX_WEIGHTS = {
    "severity_load": 0.30,
    "financial": 0.15,
    "backlog": 0.15,
    "recurrence": 0.10,
    "response": 0.10,
    "compliance": 0.10,
    "momentum": 0.10,
}
# Saturation constants for the index components (absolute, not relative).
SEVERITY_WEIGHTS = {1: 0.2, 2: 1.0, 3: 3.0, 4: 8.0, 5: 20.0}
SEVERITY_LOAD_K = 120.0         # weighted points per site per month where the component reaches ~63%
FINANCIAL_K_INR = 50_000_000    # annualised loss per site (INR) where the component reaches ~63%

MIN_INCIDENTS_FOR_REGISTER_ROW = 3
MIN_ROWS_FOR_MODEL = 300
MIN_POSITIVES_FOR_MODEL = 30

# Share at which each ratio-based index component reaches its maximum (100). These are
# defaults, not validated norms: calibrate them with the client's own risk appetite.
BACKLOG_SATURATION = 0.25       # 25% of incidents overdue / aged-open  -> backlog component = 100
RECURRENCE_SATURATION = 0.30    # 30% repeat incidents                  -> recurrence component = 100
SLA_BREACH_SATURATION = 0.50    # 50% of resolutions over SLA           -> response component = 100
COMPLIANCE_SATURATION = 0.30    # exposure = (reportable + 2 x missed deadlines) / incidents; 0.30 -> component = 100
MOMENTUM_DOUBLING = 2.0         # last-3-months load / prior-3-months load of 2x -> momentum = 100

# Statistical-cluster ("spike") detection.
SPIKE_WINDOW_WEEKS = 4
SPIKE_P_VALUE = 1e-4            # per-window ceiling; tightened by SPIKE_FAMILY_ALPHA / windows tested
SPIKE_FAMILY_ALPHA = 0.01       # family-wise false-alarm budget across every site/category window tested
SPIKE_MIN_COUNT = 6
SPIKE_MIN_RATIO = 3.0

# Triage-model validation: the latest share of incidents (by date) is held out for testing.
MODEL_TEST_FRACTION = 0.25

# --------------------------------------------------------------------------
# Public (plain-language) report policy. Conservative by default: the public
# report shows no names, IDs, sites, departments, amounts, root causes, control
# names, hotspots, time patterns, predictions or tailored recommendations.
# --------------------------------------------------------------------------
PUBLIC_POLICY = {
    "show_org_name": True,
    "show_period": True,
    "show_overall_rating": True,
    "show_direction": True,        # improving / steady / worsening (one word, no numbers)
    "show_volume_band": True,      # banded, never an exact count
    "show_quality_band": True,     # general-data summary only: how complete the records are (Good / Fair / Poor), never a figure
    "contact_line": "Raise any security concern with your site security team or the corporate security office.",
}

# --------------------------------------------------------------------------
# Report files offered for download, for BOTH reports. "pdf" and "docx" are the written reports; "py" and "r" are data packs
# (the report's tables as a Python and an R script). The exporters can also write "html": add it here to offer it again.
# --------------------------------------------------------------------------
REPORT_FORMATS = ("pdf", "docx", "py", "r")

# --------------------------------------------------------------------------
# Payments (Razorpay). Keys come from the environment only.
# --------------------------------------------------------------------------
STANDARD_REPORT_PRICE_INR = int(os.environ.get("SECTACTICS_PRICE_INR", "4999"))
CURRENCY = "INR"
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
# demo = simulated checkout (no money moves). Automatically disabled in production.
ENV = os.environ.get("SECTACTICS_ENV", "development")
DEMO_PAYMENTS_ENABLED = ENV != "production" and not (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET)
DOWNLOAD_TOKEN_TTL_S = 24 * 3600
DOWNLOAD_MAX_PER_PURCHASE = 10

# --------------------------------------------------------------------------
# Accounts and saved analyses
# --------------------------------------------------------------------------
SAVE_DAYS = int(os.environ.get("SECTACTICS_SAVE_DAYS", "30"))                  # how long a saved analysis is kept, counted from the upload
MAX_SAVED_PER_USER = int(os.environ.get("SECTACTICS_MAX_SAVED", "10"))
MAX_SAVED_MB_PER_USER = int(os.environ.get("SECTACTICS_MAX_SAVED_MB", "200"))  # total size of one person's saved files
PASSWORD_MIN = 10


def data_key() -> bytes:
    """Key that encrypts saved files on disk: env var, else a persisted random one next to the data it protects (so it
    guards against a copied disk or backup of the saved files alone, not against someone who controls this server)."""
    env = os.environ.get("SECTACTICS_DATA_KEY")
    if env:
        return env.strip().encode()
    from cryptography.fernet import Fernet
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    p = WORKSPACE / ".data_key"
    if not p.exists():
        p.write_bytes(Fernet.generate_key())
        try:
            p.chmod(0o600)
        except OSError:
            pass
    return p.read_bytes().strip()


def secret_key() -> str:
    """Flask / token-signing secret: env var, else a persisted random one."""
    env = os.environ.get("SECTACTICS_SECRET_KEY")
    if env:
        return env
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    p = WORKSPACE / ".secret_key"
    if not p.exists():
        p.write_text(os.urandom(32).hex())
        try:
            p.chmod(0o600)
        except OSError:
            pass
    return p.read_text().strip()
