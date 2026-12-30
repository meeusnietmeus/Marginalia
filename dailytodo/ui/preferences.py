"""The settings and "where was I" of this machine, for the controller: ``ClientState`` without its worries.

There may be no client state at all (the tests), and losing it costs nothing. So reading never fails
(it gives None), and a write that fails is only told to the user.
"""
from __future__ import annotations

from typing import Callable

from ..core import ResourceId, WorkspaceId
from ..storage import ClientState, ClientStateError


class Preferences:
    def __init__(self, client: ClientState | None, warn: Callable[[str], None]):
        self._client = client
        self._warn = warn

    def app(self, key: str) -> str | None:
        return self._read(lambda client: client.app_setting(key))

    def save_app(self, key: str, value: str) -> None:
        self._save(lambda client: client.set_app_setting(key, value))

    def workspace(self, workspace_id: WorkspaceId, key: str) -> str | None:
        return self._read(lambda client: client.workspace_setting(workspace_id, key))

    def save_workspace(self, workspace_id: WorkspaceId, key: str, value: str | None) -> None:
        """None removes it."""
        self._save(lambda client: client.set_workspace_setting(workspace_id, key, value))

    def try_save_workspace(self, workspace_id: WorkspaceId, key: str, value: str | None) -> str:
        """The same for when it matters: returns what went wrong, or ""."""
        return self._write(lambda client: client.set_workspace_setting(workspace_id, key, value))

    def page(self, resource_id: ResourceId) -> int | None:
        """The page a document was left on."""
        return self._read(lambda client: client.pdf_page(resource_id))

    def save_page(self, resource_id: ResourceId, page: int) -> None:
        self._write(lambda client: client.set_pdf_page(resource_id, page))

    def forget_resource(self, resource_id: ResourceId) -> None:
        self._write(lambda client: client.forget_pdf(resource_id))

    def forget_workspace(self, workspace_id: WorkspaceId) -> None:
        self._write(lambda client: client.forget_workspace(workspace_id))

    def _read(self, read: Callable[[ClientState], object]):
        if self._client is None:
            return None
        try:
            return read(self._client)
        except ClientStateError:
            return None

    def _write(self, write: Callable[[ClientState], None]) -> str:
        if self._client is None:
            return ""
        try:
            write(self._client)
        except ClientStateError as exc:
            return str(exc) or "unknown error"
        return ""

    def _save(self, write: Callable[[ClientState], None]) -> None:
        problem = self._write(write)
        if problem:
            self._warn(f"Couldn't save the setting: {problem}")
