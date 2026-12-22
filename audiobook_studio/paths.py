"""Read-only resources share a layout in the checkout and the desktop bundle."""
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[1]
EDITOR = SERVICE_ROOT / 'frontend/editor'
WORKSPACE = SERVICE_ROOT / 'frontend/dist'
EXAMPLES = SERVICE_ROOT / 'examples'
