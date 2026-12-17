from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable

from .models import RiskLevel


@dataclass(frozen=True, slots=True)
class ModuleTool:
    """A Gemini-callable operation exported by a module."""

    name: str
    description: str
    handler: Callable[[dict[str, Any]], Any]
    parameters: dict[str, Any] = field(
        default_factory=lambda: {"type": "OBJECT", "properties": {}, "required": []}
    )
    risk: RiskLevel = RiskLevel.LOW
    requires_confirmation: bool = False
    timeout_seconds: float = 30.0

    def __call__(self, params: dict[str, Any]) -> Any:
        return self.handler(params)


@dataclass(slots=True)
class KernelContext:
    """Services exposed to a plug-in, with registrations scoped to its ID."""

    module_id: str
    platform: Any
    event_bus: Any
    registry: Any
    memory: Any
    config: dict[str, Any]
    logger: Any
    _register: Callable[..., str] = field(repr=False)

    def register_capability(
        self,
        name: str,
        description: str,
        handler: Callable[[dict[str, Any]], Any],
        **options: Any,
    ) -> str:
        return self._register(self.module_id, name, description, handler, **options)


class BaseJarvisModule(ABC):
    """Lifecycle contract for optional JARVIS modules.

    UI modules may return a PyQt6 QWidget from ``get_ui_widget``. Backend-only
    modules can keep the default ``None`` implementation.
    """

    def __init__(self, kernel_context: KernelContext):
        self.ctx = kernel_context

    @property
    @abstractmethod
    def module_id(self) -> str:
        """Unique ID matching the module's manifest."""

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Name shown in the JARVIS navigation bar."""

    @abstractmethod
    async def on_load(self) -> None:
        """Initialize the module and register any capabilities."""

    @abstractmethod
    async def on_unload(self) -> None:
        """Release resources owned by this module."""

    def get_ui_widget(self) -> Any | None:
        return None

    def get_ai_tools(self) -> list[ModuleTool]:
        return []

    def get_fast_path_commands(self) -> dict[str, Callable[..., Any]]:
        return {}
