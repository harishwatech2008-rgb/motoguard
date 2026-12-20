"""Compatibility shim re-exporting CommunicationManager as ConnectionManager."""

from app.services.communication_manager import CommunicationManager as ConnectionManager

__all__ = ["ConnectionManager"]
