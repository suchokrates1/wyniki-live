"""Web page routes for v2."""
import re

from flask import Blueprint, send_from_directory
from pathlib import Path

blueprint = Blueprint('web', __name__)


def public_feature_list() -> list[str]:
    """Features switched on for this stack; only [a-z0-9-] names reach the page."""
    from ..config import settings
    raw = str(settings.public_features or "")
    return [f for f in (part.strip().lower() for part in raw.split(",")) if f and re.fullmatch(r"[a-z0-9-]+", f)]

# Get the static directory (where built HTML files are located)
STATIC_DIR = Path(__file__).parent.parent / 'static'
# Get the app root directory (for overlay files)
APP_ROOT = Path(__file__).parent.parent.parent


def _html_page(filename: str):
    """Serve a built HTML page that browsers must always revalidate."""
    response = send_from_directory(STATIC_DIR, filename)
    response.headers['Content-Type'] = 'text/html; charset=utf-8'
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@blueprint.route('/')
def index():
    """Serve main page."""
    from .series_web import branded_index, vary_host

    response = _html_page('index.html')
    response.direct_passthrough = False
    html = response.get_data(as_text=True)
    branded = branded_index(STATIC_DIR, html)
    if branded is not None:
        html = branded.get_data(as_text=True)
        response = branded
    features = public_feature_list()
    if features:
        meta = f'<meta name="bt-features" content="{" ".join(features)}">'
        html = html.replace('</head>', f'{meta}\n</head>', 1)
        response.set_data(html)
    elif branded is not None:
        response.set_data(html)
    vary_host(response)
    return response


@blueprint.route('/admin')
@blueprint.route('/admin/')
@blueprint.route('/admin.html')
def admin():
    """Serve admin page."""
    return _html_page('admin.html')


@blueprint.route('/admin/login')
@blueprint.route('/admin/login/')
@blueprint.route('/admin/invite')
def admin_login():
    """Serve the admin sign-in page; the panel sends you here without a session."""
    return _html_page('admin-login.html')


@blueprint.route('/panel')
@blueprint.route('/panel/')
def panel():
    """Serve the page with the doors for the people who run tournaments: the office, the organizer."""
    return _html_page('panel.html')


@blueprint.route('/organizer')
@blueprint.route('/organizer/')
def organizer():
    """Serve the series organizer's panel."""
    return _html_page('organizer.html')


@blueprint.route('/organizer/login')
@blueprint.route('/organizer/login/')
@blueprint.route('/organizer/invite')
def organizer_login():
    """Serve the organizer's sign-in; with ?token= it sets the password from an invitation."""
    return _html_page('organizer-login.html')


@blueprint.route('/umpire')
@blueprint.route('/umpire/')
@blueprint.route('/umpire.html')
def umpire():
    """Serve the umpire PWA (pre-match + scoring)."""
    return _html_page('umpire.html')


@blueprint.route('/umpire.webmanifest')
def umpire_manifest():
    response = send_from_directory(STATIC_DIR, 'umpire.webmanifest')
    response.headers['Content-Type'] = 'application/manifest+json'
    response.headers['Cache-Control'] = 'no-cache'
    return response


@blueprint.route('/umpire-sw.js')
def umpire_service_worker():
    response = send_from_directory(STATIC_DIR, 'umpire-sw.js')
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate'
    response.headers['CDN-Cache-Control'] = 'no-store'
    response.headers['Service-Worker-Allowed'] = '/'
    return response


@blueprint.route('/umpire-icons/<path:filename>')
def umpire_icons(filename):
    response = send_from_directory(STATIC_DIR / 'umpire-icons', filename)
    response.headers['Cache-Control'] = 'public, max-age=300, must-revalidate'
    return response


@blueprint.route('/site.webmanifest')
def site_manifest():
    from .series_web import branded_manifest, vary_host

    branded = branded_manifest(STATIC_DIR)
    if branded is not None:
        return branded
    response = send_from_directory(STATIC_DIR, 'site.webmanifest')
    response.headers['Content-Type'] = 'application/manifest+json'
    response.headers['Cache-Control'] = 'no-cache'
    return vary_host(response)


@blueprint.route('/site-sw.js')
def site_service_worker():
    response = send_from_directory(STATIC_DIR, 'site-sw.js')
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate'
    response.headers['CDN-Cache-Control'] = 'no-store'
    response.headers['Service-Worker-Allowed'] = '/'
    return response


@blueprint.route('/site-icons/<path:filename>')
def site_icons(filename):
    from .series_web import branded_icon

    def built():
        response = send_from_directory(STATIC_DIR / 'site-icons', filename)
        response.headers['Cache-Control'] = 'public, max-age=300, must-revalidate'
        return response

    return branded_icon(STATIC_DIR, filename, built)


@blueprint.route('/privacy')
@blueprint.route('/privacy/')
@blueprint.route('/privacy.html')
def privacy():
    """Serve the public privacy policy."""
    from .series_web import branded_privacy, vary_host

    response = _html_page('privacy.html')
    response.direct_passthrough = False
    branded = branded_privacy(response.get_data(as_text=True))
    if branded is not None:
        return branded
    return vary_host(response)


@blueprint.route('/office')
@blueprint.route('/office/')
@blueprint.route('/office/<int:slot>')
@blueprint.route('/office/<int:slot>/')
@blueprint.route('/office.html')
def office(slot: int | None = None):
    """Serve standalone office page."""
    return _html_page('office.html')


@blueprint.route('/embed')
@blueprint.route('/embed.html')
@blueprint.route('/embed/<lang>/<int:court>')
def embed(lang=None, court=None):
    """Serve embed page with optional language and court parameters."""
    return _html_page('embed.html')


@blueprint.route('/assets/<path:filename>')
def assets(filename):
    """Serve static assets (JS, CSS, etc.)."""
    response = send_from_directory(STATIC_DIR / 'assets', filename)
    # Cache static assets for 1 hour (they have hashed names)
    response.headers['Cache-Control'] = 'public, max-age=3600, immutable'
    return response


@blueprint.route('/overlay/<overlay_id>')
@blueprint.route('/overlay/<int:tournament_slot>/<overlay_id>')
def overlay_page(overlay_id, tournament_slot=None):
    """Serve overlay page for any preset (e.g. /overlay/1, /overlay/all, /overlay/split_1_2)."""
    return _html_page('overlay.html')


@blueprint.route('/favicon.svg')
def favicon():
    from .series_web import branded_icon

    def built():
        response = send_from_directory(STATIC_DIR / 'brand', 'favicon.svg')
        response.headers['Content-Type'] = 'image/svg+xml'
        response.headers['Cache-Control'] = 'public, max-age=86400'
        return response

    return branded_icon(STATIC_DIR, 'favicon.svg', built)


@blueprint.route('/brand/<path:filename>')
def brand_assets(filename):
    response = send_from_directory(STATIC_DIR / 'brand', filename)
    response.headers['Cache-Control'] = 'public, max-age=86400'
    return response


# Pictures uploaded through the panels live next to the database; only these folders are public
# (player photos are shown on the public profile).
PUBLIC_DATA_FOLDERS = frozenset({'series-logos', 'series-icons', 'tournament-logos', 'photos'})


@blueprint.route('/data/name-audio/<int:global_id>.mp3')
def name_audio(global_id):
    """How the lector says this player's name. Only the numbered mp3, nothing else in the folder."""
    from flask import abort

    from ..services.name_audio import audio_file

    path = audio_file(global_id)
    if not path.is_file():
        abort(404)
    response = send_from_directory(path.parent, path.name, mimetype='audio/mpeg')
    response.headers['Cache-Control'] = 'public, max-age=86400'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@blueprint.route('/data/<folder>/<filename>')
def uploaded_logo(folder, filename):
    from flask import abort

    from ..config import settings
    if folder not in PUBLIC_DATA_FOLDERS or not re.fullmatch(r'[A-Za-z0-9._-]+\.(png|jpe?g|webp|gif)', filename):
        abort(404)
    response = send_from_directory(Path(settings.database_path).parent / folder, filename)
    response.headers['Cache-Control'] = 'public, max-age=86400'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@blueprint.route('/vest-media-logo.png')
def vest_media_logo():
    """Vest Media brand mark for TV watermark (same asset as vestmedia.pl)."""
    # Docker image copies the file to /app; the Vite build also emits it into static.
    logo_dir = APP_ROOT if (APP_ROOT / 'vest-media-logo.png').is_file() else STATIC_DIR
    response = send_from_directory(logo_dir, 'vest-media-logo.png')
    response.headers['Cache-Control'] = 'public, max-age=86400'
    return response
