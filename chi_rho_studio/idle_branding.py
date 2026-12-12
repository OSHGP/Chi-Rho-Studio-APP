"""Built-in Idle branding and compatibility for saved workspace settings."""
CRS_IDLE_LAYOUT = 'chi_rho_studio'
CRS_IDLE_LOGO_URL = '/app-assets/chi_rho_studio_icon.png'
VALID_IDLE_LAYOUTS = {'logo_with_text', 'centered_logo', 'fullscreen_logo', CRS_IDLE_LAYOUT}
_LEGACY_IDLE_KEYS = {
    'idle_title', 'idle_subtitle', 'idle_logo_url', 'idle_use_church_logo',
    'idle_image_fit', 'idle_show_title', 'idle_show_subtitle',
}


def idle_layout_for(settings):
    """Missing layout in an older configured workspace keeps its old meaning."""
    fallback = 'logo_with_text' if _LEGACY_IDLE_KEYS.intersection(settings) else CRS_IDLE_LAYOUT
    layout = str(settings.get('idle_layout', fallback))
    return layout if layout in VALID_IDLE_LAYOUTS else 'logo_with_text'


def idle_text_default(settings):
    return idle_layout_for(settings) != CRS_IDLE_LAYOUT
