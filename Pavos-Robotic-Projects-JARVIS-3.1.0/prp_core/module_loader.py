from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import logging
import re
import sys
import threading
import types
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from .models import ActionResult, RiskLevel
from .module_interface import BaseJarvisModule, KernelContext, ModuleTool


class ModuleError(RuntimeError):
    pass


class ModuleState(str, Enum):
    DISCOVERED = "discovered"
    DISABLED = "disabled"
    LOADING = "loading"
    LOADED = "loaded"
    FAULTED = "faulted"
    UNLOADED = "unloaded"


@dataclass(frozen=True, slots=True)
class ModuleManifest:
    module_id: str
    name: str
    version: str
    icon: str = "◇"
    order: int = 100
    enabled: bool = True
    permissions: tuple[str, ...] = ()
    entry_point: str = "plugin.py:Plugin"

    @classmethod
    def from_dict(cls, raw: dict[str, Any], folder_name: str) -> ModuleManifest:
        module_id = str(raw.get("id", "")).strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", module_id):
            raise ModuleError("manifest.id debe ser un identificador seguro en snake_case")
        if module_id != folder_name:
            raise ModuleError("manifest.id debe coincidir con el nombre de la carpeta")

        name = str(raw.get("name", "")).strip()
        version = str(raw.get("version", "")).strip()
        if not name or len(name) > 80:
            raise ModuleError("manifest.name es obligatorio y admite hasta 80 caracteres")
        if not version or len(version) > 40:
            raise ModuleError("manifest.version es obligatorio y admite hasta 40 caracteres")

        entry_point = str(raw.get("entry_point", "plugin.py:Plugin")).strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.py:[A-Za-z_][A-Za-z0-9_]*", entry_point):
            raise ModuleError("manifest.entry_point debe tener el formato archivo.py:Clase")

        try:
            order = int(raw.get("order", 100))
        except (TypeError, ValueError) as exc:
            raise ModuleError("manifest.order debe ser un entero") from exc
        if not -10000 <= order <= 10000:
            raise ModuleError("manifest.order está fuera del rango permitido")

        permissions = raw.get("permissions", [])
        if not isinstance(permissions, list) or any(not isinstance(item, str) for item in permissions):
            raise ModuleError("manifest.permissions debe ser una lista de textos")
        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ModuleError("manifest.enabled debe ser booleano")

        return cls(
            module_id=module_id,
            name=name,
            version=version,
            icon=str(raw.get("icon", "◇"))[:8] or "◇",
            order=order,
            enabled=enabled,
            permissions=tuple(permissions),
            entry_point=entry_point,
        )


@dataclass(slots=True)
class ManagedModule:
    manifest: ModuleManifest
    folder: Path
    state: ModuleState = ModuleState.DISCOVERED
    instance: BaseJarvisModule | None = None
    error: str = ""
    capability_names: list[str] = field(default_factory=list)
    fast_path_commands: list[tuple[re.Pattern[str], Callable[..., Any]]] = field(default_factory=list)
    package_name: str = ""


class ModuleLoader:
    """Loads optional modules without making the PRP core depend on their code."""

    def __init__(self, platform: Any, modules_dir: str | Path):
        self.platform = platform
        self.modules_dir = Path(modules_dir)
        self.registry = platform.registry
        self.event_bus = platform.event_bus
        self.ui = platform.ui
        self.logger = logging.getLogger("jarvis.modules")
        self._lock = threading.RLock()
        self._modules: dict[str, ManagedModule] = {}

        try:
            from memory import memory_manager
        except ImportError:
            memory_manager = None
        self._memory = memory_manager

    def load_all_sync(self) -> list[dict[str, Any]]:
        """Startup bridge; called before JARVIS starts its Gemini event loop."""
        return asyncio.run(self.load_all())

    async def load_all(self) -> list[dict[str, Any]]:
        self.modules_dir.mkdir(parents=True, exist_ok=True)
        folders = sorted(
            (path for path in self.modules_dir.iterdir() if path.is_dir() and not path.is_symlink()),
            key=lambda path: path.name.casefold(),
        )
        candidates: list[ManagedModule] = []
        for folder in folders:
            manifest_path = folder / "manifest.json"
            if not manifest_path.is_file():
                continue
            try:
                raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ModuleError("manifest.json debe contener un objeto JSON")
                manifest = ModuleManifest.from_dict(raw, folder.name)
                managed = ManagedModule(manifest=manifest, folder=folder)
                candidates.append(managed)
            except Exception as exc:
                self._report_discovery_error(folder.name, exc)

        for managed in sorted(candidates, key=lambda item: (item.manifest.order, item.manifest.module_id)):
            with self._lock:
                self._modules[managed.manifest.module_id] = managed
            if not managed.manifest.enabled:
                managed.state = ModuleState.DISABLED
                continue
            await self._load_one(managed)
        return self.list_modules()

    async def _load_one(self, managed: ManagedModule) -> None:
        manifest = managed.manifest
        managed.state = ModuleState.LOADING
        package_name = f"jarvis_modules.{manifest.module_id}"
        managed.package_name = package_name
        try:
            entry_file, class_name = manifest.entry_point.split(":", 1)
            entry_path = (managed.folder / entry_file).resolve()
            if managed.folder.resolve() not in entry_path.parents:
                raise ModuleError("entry_point debe permanecer dentro de la carpeta del módulo")
            if not entry_path.is_file():
                raise ModuleError(f"No existe el punto de entrada {entry_file}")

            self._ensure_package(package_name, managed.folder)
            import_name = f"{package_name}.{entry_file[:-3]}"
            sys.modules.pop(import_name, None)
            spec = importlib.util.spec_from_file_location(import_name, entry_path)
            if spec is None or spec.loader is None:
                raise ModuleError("No se pudo preparar la importación del módulo")
            module = importlib.util.module_from_spec(spec)
            sys.modules[import_name] = module
            spec.loader.exec_module(module)
            plugin_class = getattr(module, class_name, None)
            if not inspect.isclass(plugin_class) or not issubclass(plugin_class, BaseJarvisModule):
                raise ModuleError(f"{class_name} debe heredar de BaseJarvisModule")

            context = KernelContext(
                module_id=manifest.module_id,
                platform=self.platform,
                event_bus=self.event_bus,
                registry=self.registry,
                memory=self._memory,
                config={
                    "base_dir": self.platform.base_dir,
                    "integrations": self.platform.integrations_store,
                },
                logger=logging.getLogger(f"jarvis.module.{manifest.module_id}"),
                _register=self.register_capability,
            )
            instance = plugin_class(context)
            managed.instance = instance
            if instance.module_id != manifest.module_id:
                raise ModuleError("module_id no coincide con manifest.id")
            if instance.display_name != manifest.name:
                raise ModuleError("display_name no coincide con manifest.name")

            await instance.on_load()
            self._register_ai_tools(manifest.module_id, instance.get_ai_tools())
            managed.fast_path_commands = self._prepare_fast_path(
                instance.get_fast_path_commands()
            )
            widget = instance.get_ui_widget()
            if widget is not None:
                if not callable(getattr(self.ui, "add_module_view", None)):
                    raise ModuleError("La interfaz no admite vistas de módulo")
                self.ui.add_module_view(manifest.module_id, manifest.name, widget, manifest.icon)

            managed.state = ModuleState.LOADED
            self.event_bus.publish(
                "module.loaded",
                {"id": manifest.module_id, "name": manifest.name, "version": manifest.version},
                "module_loader",
            )
            self.logger.info("Loaded module %s (%s)", manifest.module_id, manifest.version)
        except Exception as exc:
            await self._mark_faulted(managed, exc)

    def register_capability(
        self,
        module_id: str,
        name: str,
        description: str,
        handler: Callable[[dict[str, Any]], Any],
        *,
        risk: RiskLevel | str = RiskLevel.LOW,
        requires_confirmation: bool = False,
        timeout_seconds: float = 30.0,
        tags: tuple[str, ...] = (),
        schema: dict[str, Any] | None = None,
    ) -> str:
        managed = self._modules.get(module_id)
        if managed is None or managed.state in {ModuleState.FAULTED, ModuleState.UNLOADED}:
            raise ModuleError(f"El módulo {module_id} no está activo")
        local_name = str(name).strip()
        prefix = f"{module_id}."
        full_name = local_name if local_name.startswith(prefix) else prefix + local_name
        if not re.fullmatch(r"[a-z][a-z0-9_.]{2,95}", full_name):
            raise ModuleError("El nombre de una capacidad debe ser un identificador seguro")

        def guarded(params: dict[str, Any]) -> Any:
            try:
                return handler(params)
            except Exception as exc:
                self._mark_faulted_sync(managed, exc)
                raise

        module_tags = tuple(dict.fromkeys((*tags, "plugin", module_id)))
        self.registry.register_handler(
            full_name,
            description,
            guarded,
            risk=RiskLevel(risk),
            requires_confirmation=requires_confirmation,
            timeout_seconds=timeout_seconds,
            tags=module_tags,
            schema=schema or {},
        )
        managed.capability_names.append(full_name)
        return full_name

    def _register_ai_tools(self, module_id: str, tools: list[ModuleTool]) -> None:
        if not isinstance(tools, list):
            raise ModuleError("get_ai_tools() debe devolver una lista de ModuleTool")
        for tool in tools:
            if not isinstance(tool, ModuleTool):
                raise ModuleError("Cada herramienta debe ser una instancia de ModuleTool")
            self.register_capability(
                module_id,
                tool.name,
                tool.description,
                tool.handler,
                risk=tool.risk,
                requires_confirmation=tool.requires_confirmation,
                timeout_seconds=tool.timeout_seconds,
                schema=tool.parameters,
            )

    @staticmethod
    def _prepare_fast_path(
        commands: dict[str, Callable[..., Any]],
    ) -> list[tuple[re.Pattern[str], Callable[..., Any]]]:
        if not isinstance(commands, dict):
            raise ModuleError("get_fast_path_commands() debe devolver un diccionario")
        prepared = []
        for pattern, handler in commands.items():
            if not isinstance(pattern, str) or not callable(handler):
                raise ModuleError("Cada comando rápido requiere un patrón y una función")
            try:
                compiled = re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                raise ModuleError(f"Patrón fast-path inválido: {exc}") from exc
            prepared.append((compiled, handler))
        return prepared

    def execute_fast_path(self, text: str) -> tuple[bool, Any]:
        """Run the first matching local command; handlers receive a regex match."""
        with self._lock:
            modules = tuple(self._modules.values())
        for managed in modules:
            if managed.state != ModuleState.LOADED:
                continue
            for pattern, handler in managed.fast_path_commands:
                match = pattern.search(text)
                if match is None:
                    continue
                try:
                    result = handler(match)
                    if inspect.isawaitable(result):
                        result = asyncio.run(result)
                    return True, result
                except Exception as exc:
                    self._mark_faulted_sync(managed, exc)
                    return True, ActionResult.failure(
                        f"El módulo {managed.manifest.name} falló: {exc}",
                        error=type(exc).__name__,
                    )
        return False, None

    async def _mark_faulted(self, managed: ManagedModule, error: Exception) -> None:
        instance = self._mark_faulted_state(managed, error)
        if instance is not None:
            await self._call_unload(instance)
        self._remove_package(managed.package_name)

    def _mark_faulted_sync(self, managed: ManagedModule, error: Exception) -> None:
        instance = self._mark_faulted_state(managed, error)
        if instance is not None:
            self._unload_faulted_sync(instance)
        self._remove_package(managed.package_name)

    def _mark_faulted_state(
        self, managed: ManagedModule, error: Exception
    ) -> BaseJarvisModule | None:
        with self._lock:
            if managed.state == ModuleState.FAULTED:
                return None
            managed.error = f"{type(error).__name__}: {error}"
            managed.state = ModuleState.FAULTED
            instance, managed.instance = managed.instance, None
        self._remove_capabilities(managed)
        managed.fast_path_commands.clear()
        if self.ui and callable(getattr(self.ui, "remove_module_view", None)):
            self.ui.remove_module_view(managed.manifest.module_id)
        self.event_bus.publish(
            "module.faulted",
            {"id": managed.manifest.module_id, "error": managed.error},
            "module_loader",
        )
        self.logger.error("Module %s faulted: %s", managed.manifest.module_id, managed.error)
        if self.ui and callable(getattr(self.ui, "write_log", None)):
            self.ui.write_log(f"ERR: Módulo {managed.manifest.name} desactivado: {managed.error}")
        return instance

    @staticmethod
    async def _call_unload(instance: BaseJarvisModule) -> None:
        try:
            result = instance.on_unload()
            if inspect.isawaitable(result):
                await result
        except Exception:
            logging.getLogger("jarvis.modules").exception("Faulted module cleanup failed")

    def _unload_faulted_sync(self, instance: BaseJarvisModule) -> None:
        asyncio.run(self._call_unload(instance))

    def _remove_capabilities(self, managed: ManagedModule) -> None:
        for name in tuple(managed.capability_names):
            self.registry.unregister(name)
        managed.capability_names.clear()
        managed.fast_path_commands.clear()

    def _report_discovery_error(self, folder_name: str, error: Exception) -> None:
        detail = f"{type(error).__name__}: {error}"
        self.logger.error("Cannot load module manifest in %s: %s", folder_name, detail)
        self.event_bus.publish(
            "module.discovery_failed", {"folder": folder_name, "error": detail}, "module_loader"
        )

    @staticmethod
    def _ensure_package(package_name: str, folder: Path) -> None:
        parent_name = "jarvis_modules"
        if parent_name not in sys.modules:
            parent = types.ModuleType(parent_name)
            parent.__path__ = []
            sys.modules[parent_name] = parent
        package = types.ModuleType(package_name)
        package.__path__ = [str(folder)]
        package.__package__ = package_name
        sys.modules[package_name] = package

    @staticmethod
    def _remove_package(package_name: str) -> None:
        if not package_name:
            return
        prefix = package_name + "."
        for name in tuple(sys.modules):
            if name == package_name or name.startswith(prefix):
                sys.modules.pop(name, None)

    def owns_tool(self, name: str) -> bool:
        capability = self.registry.get(name)
        return bool(capability and "plugin" in capability.tags)

    def tool_declarations(self) -> list[dict[str, Any]]:
        declarations = []
        for item in self.registry.list("plugin"):
            schema = item.get("schema") or {}
            parameters = schema.get("parameters", schema) if isinstance(schema, dict) else {}
            parameters = self._gemini_schema(parameters)
            if not isinstance(parameters, dict):
                parameters = {}
            parameters.setdefault("type", "OBJECT")
            parameters.setdefault("properties", {})
            parameters.setdefault("required", [])
            declarations.append(
                {
                    "name": item["name"],
                    "description": item["description"],
                    "parameters": parameters,
                }
            )
        return declarations

    @classmethod
    def _gemini_schema(cls, value: Any) -> Any:
        if isinstance(value, list):
            return [cls._gemini_schema(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            result[key] = cls._gemini_schema(item)
        if isinstance(result.get("type"), str):
            result["type"] = result["type"].upper()
        return result

    def list_modules(self) -> list[dict[str, Any]]:
        with self._lock:
            values = list(self._modules.values())
        return [
            {
                "id": item.manifest.module_id,
                "name": item.manifest.name,
                "version": item.manifest.version,
                "state": item.state.value,
                "error": item.error,
                "permissions": list(item.manifest.permissions),
            }
            for item in sorted(values, key=lambda value: (value.manifest.order, value.manifest.module_id))
        ]

    async def reload(self, module_id: str) -> bool:
        managed = self._modules.get(module_id)
        if managed is None:
            return False
        await self._unload_one(managed)
        self._remove_package(managed.package_name)
        managed.instance = None
        managed.error = ""
        managed.capability_names.clear()
        managed.state = ModuleState.DISCOVERED
        if not managed.manifest.enabled:
            managed.state = ModuleState.DISABLED
            return False
        await self._load_one(managed)
        return managed.state == ModuleState.LOADED

    def reload_sync(self, module_id: str) -> bool:
        """Synchronous bridge for the Qt control-center action."""
        return asyncio.run(self.reload(module_id))

    async def unload_all(self) -> None:
        for managed in reversed(list(self._modules.values())):
            await self._unload_one(managed)

    def unload_all_sync(self) -> None:
        asyncio.run(self.unload_all())

    async def _unload_one(self, managed: ManagedModule) -> None:
        if managed.instance is not None:
            if self.ui and callable(getattr(self.ui, "remove_module_view", None)):
                self.ui.remove_module_view(managed.manifest.module_id)
            try:
                result = managed.instance.on_unload()
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:
                self.logger.warning("Module %s unload failed: %s", managed.manifest.module_id, exc)
        self._remove_capabilities(managed)
        managed.fast_path_commands.clear()
        self._remove_package(managed.package_name)
        managed.state = ModuleState.UNLOADED
