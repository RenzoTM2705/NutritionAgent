"""Capa de servicios sin interfaz, consumida por la CLI y la app de escritorio."""

from app.services.agent_service import AgentService, Resultado

__all__ = ["AgentService", "Resultado"]
