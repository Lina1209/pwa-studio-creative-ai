"""Run the stale media-upload recovery pass from the backend environment.

Example: python -m scripts.reconcile_media_uploads
Requires the server-only Supabase service key. Never run in a browser/public route.
"""
import json

from app.core.config import get_settings
from app.services.media_upload_reconciliation import reconcile_stale_media_uploads


if __name__ == "__main__":
    print(json.dumps(reconcile_stale_media_uploads(get_settings()), sort_keys=True))
