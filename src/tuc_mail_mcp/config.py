"""Read only explicitly selected configuration. Never expand password variables."""

import os
from io import StringIO
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


def environment(path: Path | None) -> dict[str, str | None]:
    values = (
        {}
        if path is None
        else dotenv_values(
            stream=StringIO(path.read_text(encoding="utf-8-sig")), interpolate=False
        )
    )
    return {**values, **os.environ}


class Settings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True, frozen=True)
    username: str = Field(alias="TUC_USERNAME", pattern=r"^[a-zA-Z0-9._-]{1,64}$", repr=False)
    password: SecretStr = Field(alias="TUC_PASSWORD", repr=False)

    @field_validator("password")
    @classmethod
    def valid_password(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if not raw or any(c in raw for c in "\0\r\n"):
            raise ValueError("Invalid password configuration")
        return value

    @property
    def login(self) -> str:
        return "tu-clausthal\\" + self.username
