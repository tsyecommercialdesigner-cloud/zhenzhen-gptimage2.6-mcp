"""Typed, allow-listed backend controls. User approvals never live in TOML."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Section(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Concurrency(Section):
    max_unfinished: int = Field(default=20, ge=1, le=20)
    max_generation: int = Field(default=6, ge=1, le=6)
    max_downloads: int = Field(default=3, ge=1, le=3)
    max_decodes: int = Field(default=1, ge=1, le=1)


class Storage(Section):
    minimum_free_space_mib: int = Field(default=2048, ge=2048, le=2048)
    reference_total_mib: int = Field(default=256, ge=256, le=256)


class Preview(Section):
    enabled: bool = True
    max_long_edge: int = Field(default=1024, ge=256, le=1024)
    max_bytes: int = Field(default=1048576, ge=65536, le=1048576)


class Logging(Section):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    max_file_mib: int = Field(default=10, ge=1, le=10)
    backup_count: int = Field(default=5, ge=1, le=5)


class Maintenance(Section):
    cleanup_check_interval_seconds: int = Field(default=3600, ge=900, le=86400)


class Options(Section):
    concurrency: Concurrency = Concurrency()
    storage: Storage = Storage()
    preview: Preview = Preview()
    logging: Logging = Logging()
    maintenance: Maintenance = Maintenance()


@dataclass(frozen=True)
class Config:
    config_dir: Path
    data_dir: Path
    env_file: Path
    options: Options
    identity: str
    errors: tuple[str, ...]
    providers: dict[str, bool]
    invalid: tuple[str, ...]


def options(root: Path):
    try:
        with (root / "config.toml").open("rb") as f:
            return Options.model_validate(tomllib.load(f))
    except FileNotFoundError:
        return Options()
    except (ValueError, ValidationError, OSError):
        raise ValueError("config.toml 配置不合法，请检查字段、类型和范围。") from None
