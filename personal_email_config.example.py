"""Template for personal_email_config.py - copy this file to ../personal_email_config.py (one
directory up from this repo's own folder, never inside it) and fill in your own values. Used by
email_social_card.py for the scheduled email/push-notification pipeline - never shipped with the
repo since it's personal/deployment-specific (real recipient addresses, a push-notification
token, and local file paths).
"""
# Push notification service (getnotifyapp.com or similar) - leave both empty to disable push.
NOTIFY_URL = ''
NOTIFY_TOKEN = ''

# Absolute path to wherever this project's own working files live on your machine (the
# "dashboard" repo/checkout, where generated charts and data get read/written from).
PROJECT_DIR = r'C:\path\to\your\lake-jesup-dashboard'

# Path to a local JSON file with your own Gmail SMTP app-password credentials, e.g.
# {"gmailUser": "you@gmail.com", "gmailAppPassword": "xxxx xxxx xxxx xxxx", "from": "you@gmail.com"}
# Keep this file OUTSIDE any git repo.
EMAIL_CONFIG_PATH = r'C:\path\to\your\email-credentials.json'

# Recipients for the personal (property-threshold-included) and public (no property data) email
# variants - see email_social_card.py's own docstring for the difference.
PERSONAL_RECIPIENTS = []
PUBLIC_RECIPIENTS = []

# Optional: a URL that is GET-pinged at the successful end of every scheduled run (leave empty to disable).
HEARTBEAT_URL = ''

