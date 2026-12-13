"""Servidor FastAPI + WebSockets para Garabato Criollo."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import random
import re
import string
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw, ImageFont

from prompts import PLAYER_AVATARS, get_prompt_suggestions, get_random_prompt
from video_exporter import export_chain_to_mp4

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
EXPORT_DIR = Path(tempfile.gettempdir()) / "garabato_criollo_exports"
EXPORT_DIR.mkdir(parents=True, exist_ok=True)

ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAX_DRAWING_BYTES = 2_500_000


def _generate_room_code(existing: set[str]) -> str:
    for _ in range(100):
        code = "".join(random.choices(ROOM_CODE_ALPHABET, k=5))
        if code not in existing:
            return code
    return uuid.uuid4().hex[:6].upper()


def _make_blank_drawing_data_url(message: str = "Sin dibujo a tiempo") -> str:
    """Genera un PNG blanco base64 como respaldo si un jugador no envió dibujo."""
    img = Image.new("RGB", (800, 600), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=32)
    except TypeError:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), message, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(((800 - tw) // 2, (600 - th) // 2), message, fill=(148, 163, 184), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


DEFAULT_TIMEOUT_DRAWING = _make_blank_drawing_data_url("Se le acabo el tiempo al pana")


@dataclass
class Player:
    id: str
    name: str
    avatar: str
    is_host: bool = False
    connected: bool = True
    websocket: Optional[WebSocket] = None

    def to_public(self, submitted: bool = False) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "avatar": self.avatar,
            "is_host": self.is_host,
            "connected": self.connected,
            "submitted": submitted,
        }


@dataclass
class ChainStep:
    step_index: int
    kind: str  # "prompt" | "drawing" | "guess"
    author_id: str
    author_name: str
    author_avatar: str
    content: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_index": self.step_index,
            "kind": self.kind,
            "author_id": self.author_id,
            "author_name": self.author_name,
            "author_avatar": self.author_avatar,
            "content": self.content,
        }


@dataclass
class Chain:
    owner_id: str
    owner_name: str
    owner_avatar: str
    steps: list[ChainStep] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "owner_id": self.owner_id,
            "owner_name": self.owner_name,
            "owner_avatar": self.owner_avatar,
            "steps": [s.to_dict() for s in self.steps],
        }


@dataclass
class Room:
    code: str
    game_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    phase: str = "lobby"  # "lobby" | "playing" | "reveal"
    players: list[Player] = field(default_factory=list)
    draw_time: int = 75
    write_time: int = 45
    total_rounds: int = 3
    current_round: int = 0
    round_kind: str = "prompt"
    round_ends_at: float = 0.0
    round_order_ids: list[str] = field(default_factory=list)
    chains: list[Chain] = field(default_factory=list)
    round_submissions: dict[str, str] = field(default_factory=dict)
    reveal_chain_idx: int = 0
    reveal_step_count: int = 1
    timer_task: Optional[asyncio.Task[None]] = None
    used_prompts: set[str] = field(default_factory=set)
    exported_videos: dict[int, str] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def get_player(self, player_id: str) -> Optional[Player]:
        for p in self.players:
            if p.id == player_id:
                return p
        return None

    def connected_players(self) -> list[Player]:
        return [p for p in self.players if p.connected]

    def ensure_host(self) -> None:
        if any(p.is_host and p.connected for p in self.players):
            return
        for p in self.players:
            p.is_host = False
        for p in self.players:
            if p.connected:
                p.is_host = True
                return
        if self.players:
            self.players[0].is_host = True

    def cancel_timer(self) -> None:
        if self.timer_task and not self.timer_task.done():
            self.timer_task.cancel()
        self.timer_task = None


class RoomManager:
    def __init__(self) -> None:
        self.rooms: dict[str, Room] = {}

    def create_room(self) -> Room:
        code = _generate_room_code(set(self.rooms.keys()))
        room = Room(code=code)
        self.rooms[code] = room
        return room

    def get_room(self, code: str) -> Optional[Room]:
        return self.rooms.get(code.strip().upper())

    def cleanup_empty(self, code: str) -> None:
        room = self.rooms.get(code)
        if not room:
            return
        if not any(p.connected for p in room.players) and room.phase == "lobby":
            room.cancel_timer()
            self.rooms.pop(code, None)


manager = RoomManager()

app = FastAPI(title="Garabato Criollo", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _round_kind_for(round_idx: int) -> str:
    if round_idx == 0:
        return "prompt"
    return "drawing" if round_idx % 2 == 1 else "guess"


def _assigned_chain_index(room: Room, player_id: str, round_idx: int) -> int:
    n = len(room.chains)
    if n == 0:
        return 0
    if player_id in room.round_order_ids:
        p_idx = room.round_order_ids.index(player_id)
    else:
        p_idx = 0
    return (p_idx + round_idx) % n


async def _send_safe(ws: Optional[WebSocket], payload: dict[str, Any]) -> bool:
    if ws is None:
        return False
    try:
        await ws.send_json(payload)
        return True
    except Exception:
        return False


def _build_state_for_player(room: Room, player: Player) -> dict[str, Any]:
    submitted_ids = set(room.round_submissions.keys())
    players_pub = [p.to_public(submitted=(p.id in submitted_ids)) for p in room.players]

    state: dict[str, Any] = {
        "type": "room_state",
        "room_code": room.code,
        "game_id": room.game_id,
        "phase": room.phase,
        "me": player.to_public(submitted=(player.id in submitted_ids)),
        "players": players_pub,
        "settings": {
            "draw_time": room.draw_time,
            "write_time": room.write_time,
        },
        "current_round": room.current_round,
        "total_rounds": room.total_rounds,
        "round_kind": room.round_kind,
        "round_ends_at": room.round_ends_at,
        "server_now": time.time(),
        "submitted_count": len(
            [pid for pid in room.round_order_ids if pid in submitted_ids]
        ),
        "expected_count": len(room.round_order_ids),
    }

    if room.phase == "playing":
        has_submitted = player.id in submitted_ids
        state["already_submitted"] = has_submitted
        if player.id in room.round_order_ids and room.chains:
            c_idx = _assigned_chain_index(room, player.id, room.current_round)
            chain = room.chains[c_idx]
            if room.current_round == 0:
                state["task"] = {
                    "kind": "prompt",
                    "prompt_suggestions": get_prompt_suggestions(3, exclude=room.used_prompts),
                }
            else:
                prev_step = chain.steps[-1]
                state["task"] = {
                    "kind": room.round_kind,
                    "source_content": prev_step.content,
                    "source_author": prev_step.author_name,
                    "source_kind": prev_step.kind,
                }
        else:
            state["task"] = {"kind": "spectator"}

    elif room.phase == "reveal":
        state["reveal"] = {
            "chain_idx": room.reveal_chain_idx,
            "step_count": room.reveal_step_count,
            "chains": [c.to_dict() for c in room.chains],
            "exported_videos": {str(k): v for k, v in room.exported_videos.items()},
        }

    return state


async def _broadcast_room_state(room: Room) -> None:
    for p in list(room.players):
        if p.connected and p.websocket is not None:
            payload = _build_state_for_player(room, p)
            ok = await _send_safe(p.websocket, payload)
            if not ok:
                p.connected = False
                p.websocket = None


async def _finalize_round_and_advance(room: Room) -> None:
    """Cierra la ronda actual, guarda en las cadenas y avanza o pasa a revelación."""
    room.cancel_timer()

    for pid in room.round_order_ids:
        c_idx = _assigned_chain_index(room, pid, room.current_round)
        chain = room.chains[c_idx]
        player = room.get_player(pid)
        author_name = player.name if player else "Pana"
        author_avatar = player.avatar if player else "🦙"

        content = room.round_submissions.get(pid)
        if not content:
            if room.round_kind == "prompt":
                content = get_random_prompt(exclude=room.used_prompts)
                room.used_prompts.add(content)
            elif room.round_kind == "drawing":
                content = DEFAULT_TIMEOUT_DRAWING
            else:
                content = "No caché ni medio (se acabó el tiempo)"

        chain.steps.append(
            ChainStep(
                step_index=room.current_round,
                kind=room.round_kind,
                author_id=pid,
                author_name=author_name,
                author_avatar=author_avatar,
                content=content,
            )
        )

    room.round_submissions.clear()

    if room.current_round + 1 < room.total_rounds:
        room.current_round += 1
        room.round_kind = _round_kind_for(room.current_round)
        duration = room.draw_time if room.round_kind == "drawing" else room.write_time
        room.round_ends_at = time.time() + duration
        _schedule_round_timer(room, room.current_round, duration)
    else:
        room.phase = "reveal"
        room.round_ends_at = 0.0
        room.reveal_chain_idx = 0
        room.reveal_step_count = 1

    await _broadcast_room_state(room)


def _schedule_round_timer(room: Room, expected_round: int, duration: int) -> None:
    room.cancel_timer()

    async def _timer_coro() -> None:
        try:
            # 1.5s de gracia para que los clientes envíen su auto-submit al llegar a 0
            await asyncio.sleep(duration + 1.5)
            async with room.lock:
                if room.phase == "playing" and room.current_round == expected_round:
                    await _finalize_round_and_advance(room)
        except asyncio.CancelledError:
            return

    room.timer_task = asyncio.create_task(_timer_coro())


async def _start_game(room: Room) -> Optional[str]:
    active = [p for p in room.players if p.connected]
    if len(active) < 2:
        return "Necesitas al menos 2 jugadores conectados para empezar la partida."

    room.game_id = uuid.uuid4().hex[:8]
    room.exported_videos.clear()
    room.round_submissions.clear()
    room.round_order_ids = [p.id for p in active]
    random.shuffle(room.round_order_ids)

    ordered_players = [room.get_player(pid) for pid in room.round_order_ids]
    room.chains = [
        Chain(owner_id=p.id, owner_name=p.name, owner_avatar=p.avatar)
        for p in ordered_players
        if p is not None
    ]

    # Con 2 jugadores aseguramos 3 pasos (Frase -> Dibujo -> Adivinanza); con >=3, 1 ronda por jugador
    room.total_rounds = max(3, len(room.chains))
    room.current_round = 0
    room.round_kind = "prompt"
    room.phase = "playing"
    room.round_ends_at = time.time() + room.write_time

    _schedule_round_timer(room, 0, room.write_time)
    await _broadcast_room_state(room)
    return None


def _validate_drawing_payload(data_url: str) -> str:
    if not isinstance(data_url, str) or not data_url.startswith("data:image/png;base64,"):
        raise ValueError("Formato de dibujo inválido (se esperaba PNG base64).")
    if len(data_url) > MAX_DRAWING_BYTES:
        raise ValueError("El dibujo es demasiado pesado.")
    return data_url


@app.get("/", response_class=HTMLResponse)
async def serve_index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "app": "Garabato Criollo"}


@app.get("/api/prompts/random")
async def api_random_prompts(count: int = 3) -> dict[str, list[str]]:
    count = max(1, min(10, count))
    return {"prompts": get_prompt_suggestions(count)}


@app.post("/api/rooms")
async def api_create_room() -> dict[str, str]:
    room = manager.create_room()
    return {"room_code": room.code}


@app.get("/api/rooms/{room_code}/exists")
async def api_room_exists(room_code: str) -> dict[str, Any]:
    room = manager.get_room(room_code)
    if not room:
        return {"exists": False}
    return {
        "exists": True,
        "phase": room.phase,
        "player_count": len(room.connected_players()),
    }


@app.post("/api/rooms/{room_code}/chains/{chain_idx}/export")
async def api_export_chain_video(room_code: str, chain_idx: int) -> dict[str, str]:
    room = manager.get_room(room_code)
    if not room:
        raise HTTPException(status_code=404, detail="Sala no encontrada.")
    if room.phase != "reveal":
        raise HTTPException(status_code=400, detail="La partida aún no está en la fase de álbum.")
    if chain_idx < 0 or chain_idx >= len(room.chains):
        raise HTTPException(status_code=404, detail="Cadena no encontrada.")

    existing_file = room.exported_videos.get(chain_idx)
    if existing_file and (EXPORT_DIR / existing_file).exists():
        return {
            "filename": existing_file,
            "download_url": f"/api/exports/{existing_file}",
        }

    chain = room.chains[chain_idx]
    safe_owner = re.sub(r"[^a-zA-Z0-9_-]", "", chain.owner_name)[:16] or "pana"
    filename = f"garabato_{room.code}_{room.game_id}_c{chain_idx + 1}_{safe_owner}.mp4"
    output_path = EXPORT_DIR / filename

    chain_payload = {
        "room_code": room.code,
        "owner_name": chain.owner_name,
        "owner_avatar": chain.owner_avatar,
        "steps": [s.to_dict() for s in chain.steps],
    }

    loop = asyncio.get_running_loop()
    try:
        await loop.run_in_executor(None, export_chain_to_mp4, chain_payload, output_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error generando video: {exc}") from exc

    room.exported_videos[chain_idx] = filename
    await _broadcast_room_state(room)
    return {
        "filename": filename,
        "download_url": f"/api/exports/{filename}",
    }


@app.get("/api/exports/{filename}")
async def api_download_export(filename: str) -> FileResponse:
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.mp4", filename):
        raise HTTPException(status_code=400, detail="Nombre de archivo inválido.")
    file_path = EXPORT_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Video no encontrado o expirado.")
    return FileResponse(
        path=str(file_path),
        media_type="video/mp4",
        filename=filename,
    )


@app.websocket("/ws/{room_code}")
async def websocket_endpoint(websocket: WebSocket, room_code: str) -> None:
    await websocket.accept()
    code = room_code.strip().upper()
    room = manager.get_room(code)

    if room is None:
        await _send_safe(
            websocket,
            {"type": "error", "message": f"La sala {code} no existe. Crea una nueva o revisa el código."},
        )
        await websocket.close(code=4004)
        return

    current_player: Optional[Player] = None

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "join":
                raw_name = str(data.get("name") or "").strip()
                name = re.sub(r"\s+", " ", raw_name)[:20]
                if not name:
                    await _send_safe(websocket, {"type": "error", "message": "Ingresa tu apodo criollo primero."})
                    continue

                avatar = str(data.get("avatar") or "").strip()
                if avatar not in PLAYER_AVATARS:
                    avatar = random.choice(PLAYER_AVATARS)

                req_player_id = str(data.get("player_id") or "").strip()

                async with room.lock:
                    existing = room.get_player(req_player_id) if req_player_id else None
                    if existing is not None:
                        existing.name = name
                        existing.avatar = avatar
                        existing.connected = True
                        existing.websocket = websocket
                        current_player = existing
                    else:
                        if room.phase != "lobby":
                            await _send_safe(
                                websocket,
                                {
                                    "type": "error",
                                    "message": "La partida ya comenzó. Espera a que terminen la ronda.",
                                },
                            )
                            continue
                        if len(room.players) >= 12:
                            await _send_safe(
                                websocket,
                                {"type": "error", "message": "La sala está llena (máximo 12 panas)."},
                            )
                            continue
                        is_host = len(room.players) == 0
                        new_player = Player(
                            id=uuid.uuid4().hex[:10],
                            name=name,
                            avatar=avatar,
                            is_host=is_host,
                            connected=True,
                            websocket=websocket,
                        )
                        room.players.append(new_player)
                        current_player = new_player

                    room.ensure_host()
                    await _broadcast_room_state(room)

            elif current_player is None:
                await _send_safe(websocket, {"type": "error", "message": "Primero únete a la sala."})
                continue

            elif msg_type == "update_avatar":
                avatar = str(data.get("avatar") or "")
                if avatar in PLAYER_AVATARS:
                    async with room.lock:
                        current_player.avatar = avatar
                        await _broadcast_room_state(room)

            elif msg_type == "update_settings":
                async with room.lock:
                    if not current_player.is_host or room.phase != "lobby":
                        continue
                    draw_time = int(data.get("draw_time", room.draw_time))
                    write_time = int(data.get("write_time", room.write_time))
                    room.draw_time = max(30, min(180, draw_time))
                    room.write_time = max(20, min(120, write_time))
                    await _broadcast_room_state(room)

            elif msg_type == "start_game":
                async with room.lock:
                    if not current_player.is_host:
                        await _send_safe(
                            websocket,
                            {"type": "error", "message": "Solo el anfitrión puede iniciar la partida."},
                        )
                        continue
                    if room.phase != "lobby":
                        continue
                    err = await _start_game(room)
                    if err:
                        await _send_safe(websocket, {"type": "error", "message": err})

            elif msg_type == "request_prompt":
                suggestions = get_prompt_suggestions(3, exclude=room.used_prompts)
                await _send_safe(
                    websocket,
                    {"type": "prompt_suggestions", "prompts": suggestions},
                )

            elif msg_type == "submit_step":
                async with room.lock:
                    if room.phase != "playing":
                        continue
                    if current_player.id not in room.round_order_ids:
                        continue
                    raw_content = data.get("content", "")

                    if room.round_kind == "drawing":
                        try:
                            content = _validate_drawing_payload(str(raw_content))
                        except ValueError as exc:
                            await _send_safe(websocket, {"type": "error", "message": str(exc)})
                            continue
                    else:
                        text = re.sub(r"\s+", " ", str(raw_content)).strip()[:180]
                        if not text:
                            if room.round_kind == "prompt":
                                text = get_random_prompt(exclude=room.used_prompts)
                            else:
                                text = "Ni idea, qué bestia 😅"
                        if room.round_kind == "prompt":
                            room.used_prompts.add(text)
                        content = text

                    room.round_submissions[current_player.id] = content

                    # Si todos los jugadores conectados de la ronda enviaron, avanzamos de una
                    expected_connected = [
                        pid
                        for pid in room.round_order_ids
                        if (p := room.get_player(pid)) is not None and p.connected
                    ]
                    if expected_connected and all(
                        pid in room.round_submissions for pid in expected_connected
                    ):
                        await _finalize_round_and_advance(room)
                    else:
                        await _broadcast_room_state(room)

            elif msg_type == "reveal_nav":
                async with room.lock:
                    if room.phase != "reveal" or not current_player.is_host or not room.chains:
                        continue
                    action = data.get("action")
                    chain = room.chains[room.reveal_chain_idx]
                    max_steps = len(chain.steps)
                    if action == "next_step":
                        if room.reveal_step_count < max_steps:
                            room.reveal_step_count += 1
                    elif action == "reveal_all":
                        room.reveal_step_count = max_steps
                    elif action == "next_chain":
                        if room.reveal_chain_idx + 1 < len(room.chains):
                            room.reveal_chain_idx += 1
                            room.reveal_step_count = 1
                    elif action == "prev_chain":
                        if room.reveal_chain_idx > 0:
                            room.reveal_chain_idx -= 1
                            room.reveal_step_count = len(room.chains[room.reveal_chain_idx].steps)
                    elif action == "select_chain":
                        idx = int(data.get("chain_idx", 0))
                        if 0 <= idx < len(room.chains):
                            room.reveal_chain_idx = idx
                            room.reveal_step_count = len(room.chains[idx].steps)
                    await _broadcast_room_state(room)

            elif msg_type == "back_to_lobby":
                async with room.lock:
                    if not current_player.is_host:
                        continue
                    room.cancel_timer()
                    room.phase = "lobby"
                    room.chains.clear()
                    room.round_submissions.clear()
                    room.round_order_ids.clear()
                    room.exported_videos.clear()
                    room.current_round = 0
                    # Limpiar desconectados en lobby
                    room.players = [p for p in room.players if p.connected]
                    room.ensure_host()
                    await _broadcast_room_state(room)

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if current_player is not None:
            async with room.lock:
                current_player.connected = False
                current_player.websocket = None
                if room.phase == "lobby":
                    room.players = [p for p in room.players if p.id != current_player.id]
                room.ensure_host()

                if room.phase == "playing":
                    expected_connected = [
                        pid
                        for pid in room.round_order_ids
                        if (p := room.get_player(pid)) is not None and p.connected
                    ]
                    if expected_connected and all(
                        pid in room.round_submissions for pid in expected_connected
                    ):
                        await _finalize_round_and_advance(room)
                    else:
                        await _broadcast_room_state(room)
                else:
                    await _broadcast_room_state(room)
                    manager.cleanup_empty(room.code)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
