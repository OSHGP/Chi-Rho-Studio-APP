from __future__ import annotations

import base64
import hashlib
import json
import uuid
from typing import Any

from PySide6.QtCore import QObject, QUrl, Signal

from .obs_transitions import (
    DEFAULT_OBS_TRANSITION,
    DEFAULT_OBS_TRANSITION_DURATION,
    normalize_transition_duration,
    normalize_transition_list,
    normalize_transition_name,
    transition_is_fixed,
)

try:
    from PySide6.QtWebSockets import QWebSocket
except ImportError:  # pragma: no cover - depends on the packaged Qt modules
    QWebSocket = None  # type: ignore[assignment]


class ObsWebSocketClient(QObject):
    """Small obs-websocket 5.x client built on Qt WebSockets.

    Chi Rho Studio only needs connection state, scene discovery/switching, the
    current Program scene, transition control, and read-only stream status.  Keeping this narrow
    avoids adding a second Python networking dependency to portable builds.
    """

    connectionStateChanged = Signal(str, str)
    readyChanged = Signal(bool)
    scenesChanged = Signal(list)
    currentSceneChanged = Signal(str)
    transitionsChanged = Signal(list)
    currentTransitionChanged = Signal(str, int)
    streamStateChanged = Signal(bool, str)
    requestFailed = Signal(str, str)

    SCENE_TRANSITION_OUTPUT_SUBSCRIPTIONS = (1 << 2) | (1 << 4) | (1 << 6)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.host = "127.0.0.1"
        self.port = 4455
        self.password = ""
        self.scenes: list[str] = []
        self.current_scene = ""
        self.transitions = normalize_transition_list([])
        self.current_transition = DEFAULT_OBS_TRANSITION
        self.current_transition_duration = DEFAULT_OBS_TRANSITION_DURATION
        self.stream_active = False
        self.stream_state = "OBS_WEBSOCKET_OUTPUT_STOPPED"
        self._ready = False
        self._manual_disconnect = False
        self._pending: dict[str, str] = {}
        self._pending_batches: dict[str, str] = {}
        self._socket = None
        if QWebSocket is not None:
            self._socket = QWebSocket("Chi Rho Studio")
            self._socket.connected.connect(self._socket_connected)
            self._socket.disconnected.connect(self._socket_disconnected)
            self._socket.textMessageReceived.connect(self._text_message_received)
            error_signal = getattr(self._socket, "errorOccurred", None)
            if error_signal is not None:
                error_signal.connect(self._socket_error)

    @property
    def available(self) -> bool:
        return self._socket is not None

    @property
    def ready(self) -> bool:
        return self._ready

    def configure(self, host: str, port: int, password: str) -> None:
        self.host = str(host or "127.0.0.1").strip() or "127.0.0.1"
        try:
            self.port = max(1, min(65535, int(port)))
        except (TypeError, ValueError):
            self.port = 4455
        self.password = str(password or "")

    def connect_to_obs(self) -> None:
        if self._socket is None:
            self.connectionStateChanged.emit(
                "error", "Qt WebSockets is not available in this build."
            )
            return
        if self._ready:
            return
        self._manual_disconnect = False
        self._pending.clear()
        self._pending_batches.clear()
        self.connectionStateChanged.emit("connecting", "Connecting to OBS…")
        self._socket.open(QUrl(f"ws://{self.host}:{self.port}"))

    def disconnect_from_obs(self) -> None:
        self._manual_disconnect = True
        self._set_ready(False)
        if self._socket is not None:
            self._socket.close()
        self.connectionStateChanged.emit("disconnected", "Disconnected")

    def toggle_connection(self) -> None:
        if self._ready:
            self.disconnect_from_obs()
        else:
            self.connect_to_obs()

    def refresh_status(self) -> None:
        if not self._ready:
            return
        self._send_request("GetSceneList")
        self._send_request("GetSceneTransitionList")
        self._send_request("GetCurrentSceneTransition")
        self._send_request("GetStreamStatus")

    def refresh_transitions(self) -> bool:
        """Request the current transition catalog from OBS.

        Settings can call this while the dialog remains open after the operator
        creates, renames, or removes a transition in OBS.  The normal
        ``transitionsChanged`` signal updates every transition field in place.
        """

        if not self._ready:
            return False
        self._send_request("GetSceneTransitionList")
        self._send_request("GetCurrentSceneTransition")
        return True

    def set_current_program_scene(
        self,
        scene_name: str,
        transition_name: str = DEFAULT_OBS_TRANSITION,
        transition_duration: int = DEFAULT_OBS_TRANSITION_DURATION,
    ) -> bool:
        scene = str(scene_name or "").strip()
        if not self._ready or not scene:
            return False
        if scene == self.current_scene:
            return True

        transition = normalize_transition_name(transition_name)
        duration = normalize_transition_duration(transition_duration)
        requests: list[dict[str, Any]] = [
            {
                "requestType": "SetCurrentSceneTransition",
                "requestData": {"transitionName": transition},
            }
        ]
        if not transition_is_fixed(self.transitions, transition):
            requests.append(
                {
                    "requestType": "SetCurrentSceneTransitionDuration",
                    "requestData": {"transitionDuration": duration},
                }
            )
        requests.append(
            {
                "requestType": "SetCurrentProgramScene",
                "requestData": {"sceneName": scene},
            }
        )
        self._send_request_batch(requests, "SetCurrentProgramScene")
        return True

    def _set_ready(self, ready: bool) -> None:
        ready = bool(ready)
        if ready == self._ready:
            return
        self._ready = ready
        self.readyChanged.emit(ready)

    def _socket_connected(self) -> None:
        # The WebSocket transport is open, but OBS does not accept requests
        # until the Hello/Identify handshake completes.
        self.connectionStateChanged.emit("connecting", "Authenticating with OBS…")

    def _socket_disconnected(self) -> None:
        was_ready = self._ready
        self._set_ready(False)
        self._pending.clear()
        self._pending_batches.clear()
        if self._manual_disconnect:
            self.connectionStateChanged.emit("disconnected", "Disconnected")
            return
        reason = "OBS disconnected"
        if self._socket is not None:
            try:
                close_reason = str(self._socket.closeReason() or "").strip()
            except RuntimeError:
                close_reason = ""
            if close_reason:
                reason = close_reason
        self.connectionStateChanged.emit(
            "error" if was_ready else "disconnected", reason
        )

    def _socket_error(self, _error) -> None:
        if self._manual_disconnect or self._socket is None:
            return
        message = str(self._socket.errorString() or "OBS connection error")
        self.connectionStateChanged.emit("error", message)

    def _send_json(self, payload: dict[str, Any]) -> None:
        if self._socket is None:
            return
        self._socket.sendTextMessage(
            json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        )

    def _send_request(
        self, request_type: str, request_data: dict[str, Any] | None = None
    ) -> str:
        request_id = str(uuid.uuid4())
        data: dict[str, Any] = {
            "requestType": str(request_type),
            "requestId": request_id,
        }
        if request_data:
            data["requestData"] = request_data
        self._pending[request_id] = str(request_type)
        self._send_json({"op": 6, "d": data})
        return request_id

    def _send_request_batch(
        self, requests: list[dict[str, Any]], label: str
    ) -> str:
        request_id = str(uuid.uuid4())
        self._pending_batches[request_id] = str(label or "RequestBatch")
        self._send_json(
            {
                "op": 8,
                "d": {
                    "requestId": request_id,
                    "haltOnFailure": True,
                    "executionType": 0,
                    "requests": list(requests),
                },
            }
        )
        return request_id

    @staticmethod
    def _authentication_response(password: str, salt: str, challenge: str) -> str:
        secret_digest = hashlib.sha256(
            (str(password) + str(salt)).encode("utf-8")
        ).digest()
        secret = base64.b64encode(secret_digest).decode("ascii")
        auth_digest = hashlib.sha256(
            (secret + str(challenge)).encode("utf-8")
        ).digest()
        return base64.b64encode(auth_digest).decode("ascii")

    def _text_message_received(self, message: str) -> None:
        try:
            payload = json.loads(str(message))
            op = int(payload.get("op", -1))
            data = payload.get("d", {})
            if not isinstance(data, dict):
                data = {}
        except (TypeError, ValueError, json.JSONDecodeError):
            return

        if op == 0:
            self._handle_hello(data)
        elif op == 2:
            self._handle_identified(data)
        elif op == 5:
            self._handle_event(data)
        elif op == 7:
            self._handle_request_response(data)
        elif op == 9:
            self._handle_request_batch_response(data)

    def _handle_hello(self, data: dict[str, Any]) -> None:
        try:
            server_rpc = max(1, int(data.get("rpcVersion", 1)))
        except (TypeError, ValueError):
            server_rpc = 1
        identify: dict[str, Any] = {
            "rpcVersion": min(server_rpc, 1),
            "eventSubscriptions": self.SCENE_TRANSITION_OUTPUT_SUBSCRIPTIONS,
        }
        authentication = data.get("authentication")
        if isinstance(authentication, dict):
            salt = str(authentication.get("salt", ""))
            challenge = str(authentication.get("challenge", ""))
            identify["authentication"] = self._authentication_response(
                self.password, salt, challenge
            )
        self._send_json({"op": 1, "d": identify})

    def _handle_identified(self, _data: dict[str, Any]) -> None:
        self._set_ready(True)
        self.connectionStateChanged.emit("connected", "Connected")
        self.refresh_status()

    def _handle_event(self, data: dict[str, Any]) -> None:
        event_type = str(data.get("eventType", ""))
        event_data = data.get("eventData", {})
        if not isinstance(event_data, dict):
            event_data = {}
        if event_type == "CurrentProgramSceneChanged":
            self._update_current_scene(str(event_data.get("sceneName", "")))
        elif event_type == "SceneListChanged":
            self._send_request("GetSceneList")
        elif event_type == "CurrentSceneTransitionChanged":
            self.current_transition = str(event_data.get("transitionName", "")).strip() or DEFAULT_OBS_TRANSITION
            self.currentTransitionChanged.emit(
                self.current_transition, self.current_transition_duration
            )
        elif event_type == "CurrentSceneTransitionDurationChanged":
            self.current_transition_duration = normalize_transition_duration(
                event_data.get("transitionDuration", DEFAULT_OBS_TRANSITION_DURATION)
            )
            self.currentTransitionChanged.emit(
                self.current_transition, self.current_transition_duration
            )
        elif event_type == "StreamStateChanged":
            self._update_stream_state(
                bool(event_data.get("outputActive", False)),
                str(event_data.get("outputState", "")),
            )

    def _handle_request_response(self, data: dict[str, Any]) -> None:
        request_id = str(data.get("requestId", ""))
        request_type = str(
            data.get("requestType", self._pending.get(request_id, ""))
        )
        self._pending.pop(request_id, None)
        status = data.get("requestStatus", {})
        if not isinstance(status, dict):
            status = {}
        if not bool(status.get("result", False)):
            comment = str(status.get("comment", "Request failed"))
            self.requestFailed.emit(request_type, comment)
            return
        response = data.get("responseData", {})
        if not isinstance(response, dict):
            response = {}

        if request_type == "GetSceneList":
            scene_names: list[str] = []
            for scene in response.get("scenes", []):
                if isinstance(scene, dict):
                    name = str(scene.get("sceneName", "")).strip()
                    if name and name not in scene_names:
                        scene_names.append(name)
            self.scenes = scene_names
            self.scenesChanged.emit(list(scene_names))
            current = str(
                response.get("currentProgramSceneName")
                or response.get("sceneName")
                or ""
            )
            self._update_current_scene(current)
        elif request_type == "GetCurrentProgramScene":
            self._update_current_scene(
                str(
                    response.get("sceneName")
                    or response.get("currentProgramSceneName")
                    or ""
                )
            )
        elif request_type == "GetSceneTransitionList":
            transitions = normalize_transition_list(response.get("transitions", []))
            self.transitions = transitions
            self.transitionsChanged.emit(list(transitions))
            current = str(response.get("currentSceneTransitionName", "")).strip()
            if current:
                self.current_transition = current
        elif request_type == "GetCurrentSceneTransition":
            self.current_transition = normalize_transition_name(
                response.get("transitionName")
            )
            if response.get("transitionDuration") is not None:
                self.current_transition_duration = normalize_transition_duration(
                    response.get("transitionDuration")
                )
            self.currentTransitionChanged.emit(
                self.current_transition, self.current_transition_duration
            )
        elif request_type == "GetStreamStatus":
            self._update_stream_state(
                bool(response.get("outputActive", False)),
                str(response.get("outputState", "")),
            )

    def _handle_request_batch_response(self, data: dict[str, Any]) -> None:
        request_id = str(data.get("requestId", ""))
        label = self._pending_batches.pop(request_id, "RequestBatch")
        results = data.get("results", [])
        if not isinstance(results, list):
            return
        for result in results:
            if not isinstance(result, dict):
                continue
            request_type = str(result.get("requestType", label))
            status = result.get("requestStatus", {})
            if not isinstance(status, dict):
                status = {}
            if not bool(status.get("result", False)):
                self.requestFailed.emit(
                    request_type, str(status.get("comment", "Request failed"))
                )
                break

    def _update_current_scene(self, scene_name: str) -> None:
        scene = str(scene_name or "").strip()
        if scene == self.current_scene:
            return
        self.current_scene = scene
        self.currentSceneChanged.emit(scene)

    def _update_stream_state(self, active: bool, state: str) -> None:
        active = bool(active)
        state = str(state or "")
        if active == self.stream_active and state == self.stream_state:
            return
        self.stream_active = active
        self.stream_state = state
        self.streamStateChanged.emit(active, state)
