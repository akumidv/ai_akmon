"""Tracker resources and the registry of their adapters (ADR 0036/D02, D06; design task-model §4).

A resource is declared in the project's record, one ``[trackers.<name>]`` section each: ``kind`` picks the
adapter, ``url`` the place, ``token_env`` the environment variable the credential is read from; any other string
key is the adapter's own option. An adapter is found in a :class:`Registry` by that kind. The entry point
registers akmon's own (``local`` and ``github``); a project or a package registers another from outside by
naming a module in the declaration, ``adapter = "pkg.module"``, a module that exposes the documented factory::

    def create_adapter(resource: Resource, context: Context) -> Adapter: ...

The adapter it returns has a ``mode`` (the contract mode its descriptions are checked in) and
``read(key) -> Task``. The record, the environment and the texts are read at the entry point and arrive in the
:class:`Context`; nothing here reads them itself. Stdlib-only; nothing happens at import time.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

sys.path.insert(0, str(Path(__file__).resolve().parent))

import task_model

LOCAL = "local"
_FACTORY = "create_adapter"


@dataclass(frozen=True)
class Resource:
    """One declared tracker: its name in a task id, its kind, and what the kind's adapter reads."""

    name: str
    kind: str
    url: str = ""
    token_env: str = ""
    adapter: str = ""
    options: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Context:
    """What an adapter is built from: the project root, the environment and the texts, all read by the entry point."""

    root: Path
    environment: Mapping[str, str]
    texts: Mapping


class Adapter(Protocol):
    """What the task logic asks of a tracker: the contract mode of its descriptions and the read of one task."""

    mode: str

    def read(self, key: str) -> task_model.Task:
        """The task ``key`` names in this tracker."""


Factory = Callable[[Resource, Context], Adapter]


def _table_problem(table: object, texts: Mapping) -> str:
    if not isinstance(table, dict):
        return texts["tracker_problems"]["not_table"]
    if not isinstance(table.get("kind"), str) or not table["kind"]:
        return texts["tracker_problems"]["no_kind"]
    if any(not isinstance(value, str) for value in table.values()):
        return texts["tracker_problems"]["not_strings"]
    return ""


def resources_of(record: Mapping, texts: Mapping) -> dict[str, Resource]:
    """The resources the record's ``[trackers.<name>]`` sections declare, by name.

    Raises:
        TaskError: a section is not a table of strings with a ``kind``.
    """
    declared = record.get("trackers", {})
    resources: dict[str, Resource] = {}
    for name, table in declared.items() if isinstance(declared, dict) else ():
        problem = _table_problem(table, texts)
        if problem:
            raise task_model.error(texts, "bad_tracker", resource=name, record=texts["record_file"], problem=problem)
        known = {"kind", "url", "token_env", "adapter"}
        options = {key: value for key, value in table.items() if key not in known}
        resources[name] = Resource(
            name, table["kind"], table.get("url", ""), table.get("token_env", ""), table.get("adapter", ""), options
        )
    return resources


def resource_of(task_id: task_model.TaskId, resources: Mapping[str, Resource], texts: Mapping) -> Resource:
    """The resource ``task_id`` names; ``local`` needs no declaration.

    Raises:
        TaskError: the resource is not declared, naming the section to add.
    """
    if task_id.resource in resources:
        return resources[task_id.resource]
    if task_id.resource == LOCAL:
        return Resource(LOCAL, LOCAL)
    raise task_model.error(
        texts, "undeclared_resource", id=task_id, resource=task_id.resource, record=texts["record_file"]
    )


def token_of(resource: Resource, context: Context) -> str:
    """The credential the resource's ``token_env`` names, read from the context's environment.

    Raises:
        TaskError: the declaration names no variable, or the variable is not set (one line naming it).
    """
    if not resource.token_env:
        raise task_model.error(context.texts, "no_token_env", resource=resource.name)
    token = context.environment.get(resource.token_env, "")
    if not token:
        raise task_model.error(
            context.texts, "missing_token", variable=resource.token_env, url=resource.url or resource.name
        )
    return token


def _outside_factory(resource: Resource, texts: Mapping) -> Factory:
    try:
        module = importlib.import_module(resource.adapter)
    except ImportError as exc:
        raise task_model.error(
            texts, "adapter_import", resource=resource.name, module=resource.adapter, reason=exc
        ) from exc
    factory = getattr(module, texts["adapter_factory"], None)
    if not callable(factory):
        raise task_model.error(texts, "adapter_factory", resource=resource.name, module=resource.adapter)
    return factory


class Registry:
    """The adapters known by kind; the entry point fills it, an outside kind joins it from its declaration."""

    def __init__(self) -> None:
        self._factories: dict[str, Factory] = {}

    def register(self, kind: str, factory: Factory) -> None:
        """Make ``factory`` the builder of the adapters of ``kind``, replacing an earlier one."""
        self._factories[kind] = factory

    def kinds(self) -> tuple[str, ...]:
        """The registered kinds, sorted."""
        return tuple(sorted(self._factories))

    def adapter_for(self, resource: Resource, context: Context) -> Adapter:
        """The adapter of ``resource``, found by its kind.

        A kind akmon does not register is registered here from the module the declaration names.

        Raises:
            TaskError: the kind is unknown and the declaration names no module, naming the registered kinds
                and how to register one; the module cannot be imported or exposes no factory.
        """
        if resource.kind not in self._factories:
            if not resource.adapter:
                raise task_model.error(
                    context.texts,
                    "unknown_kind",
                    resource=resource.name,
                    kind=resource.kind,
                    kinds=", ".join(self.kinds()),
                )
            self.register(resource.kind, _outside_factory(resource, context.texts))
        return self._factories[resource.kind](resource, context)


def locate(
    task_id: task_model.TaskId, resources: Mapping[str, Resource], registry: Registry, context: Context
) -> Adapter:
    """The adapter that reads ``task_id``: its resource resolved from the declarations, then its kind's adapter."""
    return registry.adapter_for(resource_of(task_id, resources, context.texts), context)
