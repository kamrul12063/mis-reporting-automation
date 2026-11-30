"""Runtime configuration. Secrets come from the environment, never from code."""
from __future__ import annotations

import getpass
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

# Endpoint paths are placeholders; map them to your MIS in .env / config.json.
DEFAULT_ENDPOINTS = {
    "order_balance": "Planning/loadOrderWiseBalanceReport",
    "order_list": "Planning/loadOrderList",
    "monthly_report": "RPT/LoadMonthlyReport",
    "transfer_report": "KnitProgram/loadTransferRequisitionReport",
    "process_loss": "RPT/loadProcessLoss",
}


@dataclass
class Settings:
    base_url: str
    user: str
    password: str = field(repr=False)
    timeout: int = 60
    endpoints: dict = field(default_factory=lambda: dict(DEFAULT_ENDPOINTS))
    merchandiser_map_file: Path | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        base_url = os.environ.get("MIS_BASE_URL")
        if not base_url:
            raise SystemExit("Set MIS_BASE_URL (see .env.example) or use --demo")
        user = os.environ.get("MIS_USER") or input("Employee ID: ")
        password = os.environ.get("MIS_PASSWORD") or getpass.getpass("Password: ")
        mapping = os.environ.get("MERCHANDISER_MAP")
        return cls(base_url, user, password, merchandiser_map_file=Path(mapping) if mapping else None)

    def merchandiser_map(self) -> dict[str, str]:
        if self.merchandiser_map_file and self.merchandiser_map_file.exists():
            return json.loads(self.merchandiser_map_file.read_text(encoding="utf-8"))
        return {}
