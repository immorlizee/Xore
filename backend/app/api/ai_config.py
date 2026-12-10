"""AI model provider configuration and switching endpoints (persisted under backend/data/)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

ai_config_router = APIRouter(prefix="/api/v1/ai", tags=["ai-config"])

_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_CONFIG_FILE = _DATA_DIR / "ai_config.json"


class AIProfileStored(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=80)
    role: Literal["primary", "vision_fallback"] = "primary"
    provider: str = Field(default="openai_compatible")
    base_url: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    api_key: str = Field(default="")
    enabled: bool = True


class AIProfilePublic(BaseModel):
    id: str
    name: str
    role: Literal["primary", "vision_fallback"]
    provider: str
    base_url: str
    model: str
    has_api_key: bool
    api_key_masked: str
    enabled: bool


class AIProfileUpsertRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=80)
    role: Literal["primary", "vision_fallback"] = "primary"
    provider: str = Field(default="openai_compatible")
    base_url: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    api_key: str | None = Field(
        default=None,
        description="Leave None or empty to keep existing API key when updating",
    )
    enabled: bool = True


class AIActivateRequest(BaseModel):
    active_primary_id: str | None = None
    active_vision_id: str | None = None


class AIConfigStored(BaseModel):
    active_primary_id: str = "deepseek-primary"
    active_vision_id: str = "ui-tars-vision"
    profiles: list[AIProfileStored] = Field(default_factory=list)


class AIConfigResponse(BaseModel):
    active_primary_id: str
    active_vision_id: str
    profiles: list[AIProfilePublic]


def _mask_key(key: str) -> str:
    clean = key.strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "*" * len(clean)
    return f"{clean[:5]}****{clean[-4:]}"


def _default_config() -> AIConfigStored:
    return AIConfigStored(
        active_primary_id="deepseek-primary",
        active_vision_id="ui-tars-vision",
        profiles=[
            AIProfileStored(
                id="deepseek-primary",
                name="DeepSeek (主推理)",
                role="primary",
                provider="deepseek",
                base_url="https://api.deepseek.com/v1",
                model="deepseek-chat",
                api_key="",
                enabled=True,
            ),
            AIProfileStored(
                id="ui-tars-vision",
                name="UI-TARS (视觉兜底)",
                role="vision_fallback",
                provider="ui_tars",
                base_url="https://ark.cn-beijing.volces.com/api/v3",
                model="doubao-1-5-ui-tars-250428",
                api_key="",
                enabled=True,
            ),
        ],
    )


def load_ai_config() -> AIConfigStored:
    if not _CONFIG_FILE.is_file():
        cfg = _default_config()
        save_ai_config(cfg)
        return cfg
    try:
        raw = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
        return AIConfigStored.model_validate(raw)
    except Exception:
        cfg = _default_config()
        save_ai_config(cfg)
        return cfg


def save_ai_config(cfg: AIConfigStored) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    _CONFIG_FILE.write_text(
        json.dumps(cfg.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _to_public(cfg: AIConfigStored) -> AIConfigResponse:
    return AIConfigResponse(
        active_primary_id=cfg.active_primary_id,
        active_vision_id=cfg.active_vision_id,
        profiles=[
            AIProfilePublic(
                id=p.id,
                name=p.name,
                role=p.role,
                provider=p.provider,
                base_url=p.base_url,
                model=p.model,
                has_api_key=bool(p.api_key.strip()),
                api_key_masked=_mask_key(p.api_key),
                enabled=p.enabled,
            )
            for p in cfg.profiles
        ],
    )


@ai_config_router.get("/config", response_model=AIConfigResponse)
def get_ai_config() -> AIConfigResponse:
    return _to_public(load_ai_config())


@ai_config_router.post("/config/profiles", response_model=AIConfigResponse)
def upsert_ai_profile(req: AIProfileUpsertRequest) -> AIConfigResponse:
    cfg = load_ai_config()
    existing = next((p for p in cfg.profiles if p.id == req.id), None)
    if existing:
        existing.name = req.name
        existing.role = req.role
        existing.provider = req.provider
        existing.base_url = req.base_url.strip()
        existing.model = req.model.strip()
        existing.enabled = req.enabled
        if req.api_key is not None and req.api_key.strip():
            existing.api_key = req.api_key.strip()
    else:
        cfg.profiles.append(
            AIProfileStored(
                id=req.id.strip(),
                name=req.name.strip(),
                role=req.role,
                provider=req.provider.strip(),
                base_url=req.base_url.strip(),
                model=req.model.strip(),
                api_key=(req.api_key or "").strip(),
                enabled=req.enabled,
            )
        )
    save_ai_config(cfg)
    return _to_public(cfg)


@ai_config_router.post("/config/activate", response_model=AIConfigResponse)
def activate_ai_profile(req: AIActivateRequest) -> AIConfigResponse:
    cfg = load_ai_config()
    ids = {p.id for p in cfg.profiles}
    if req.active_primary_id is not None:
        if req.active_primary_id not in ids:
            raise HTTPException(status_code=404, detail="Primary profile not found.")
        cfg.active_primary_id = req.active_primary_id
    if req.active_vision_id is not None:
        if req.active_vision_id not in ids:
            raise HTTPException(status_code=404, detail="Vision profile not found.")
        cfg.active_vision_id = req.active_vision_id
    save_ai_config(cfg)
    return _to_public(cfg)


@ai_config_router.delete("/config/profiles/{profile_id}", response_model=AIConfigResponse)
def delete_ai_profile(profile_id: str) -> AIConfigResponse:
    cfg = load_ai_config()
    next_profiles = [p for p in cfg.profiles if p.id != profile_id]
    if len(next_profiles) == len(cfg.profiles):
        raise HTTPException(status_code=404, detail="Profile not found.")
    cfg.profiles = next_profiles
    if cfg.active_primary_id == profile_id:
        cfg.active_primary_id = next(
            (p.id for p in cfg.profiles if p.role == "primary"),
            cfg.profiles[0].id if cfg.profiles else "",
        )
    if cfg.active_vision_id == profile_id:
        cfg.active_vision_id = next(
            (p.id for p in cfg.profiles if p.role == "vision_fallback"),
            cfg.profiles[0].id if cfg.profiles else "",
        )
    save_ai_config(cfg)
    return _to_public(cfg)
