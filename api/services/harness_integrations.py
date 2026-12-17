"""Registered startup/setup adapters; separate from transcript and engine providers."""
from api.services import antigravity_integration, cursor_integration

LOCAL = {cursor_integration.ID: cursor_integration, antigravity_integration.ID: antigravity_integration}
