"""Modul persistensi data menggunakan pathlib.Path dan json."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from exceptions.custom_exceptions import DataCorruptedError, StorageError

_SECTIONS: tuple[str, ...] = (
    "products",
    "customers",
    "orders",
    "transaction_logs",
)


class DataStorage:
    """Mengelola operasi baca dan tulis status aplikasi ke berkas JSON."""

    def __init__(self, filepath: str | Path = "data/app_data.json") -> None:
        self.filepath: Path = Path(filepath)

    def save_data(self, payload: dict[str, Any]) -> None:
        """Menyimpan dictionary status aplikasi ke berkas JSON."""
        temp_path = self.filepath.with_suffix(f"{self.filepath.suffix}.tmp")
        try:
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
            with temp_path.open("w", encoding="utf-8") as file:
                json.dump(payload, file, indent=4, ensure_ascii=False)
            temp_path.replace(self.filepath)
        except (OSError, TypeError, ValueError) as exc:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass  # Pembersihan gagal tidak boleh menutupi error asli
            raise StorageError(
                f"Gagal menyimpan berkas '{self.filepath}': {exc}"
            ) from exc

    def load_data(self) -> dict[str, Any]:
        """Memuat status aplikasi dari berkas JSON secara aman."""
        if not self.filepath.exists():
            return {section: [] for section in _SECTIONS}

        try:
            with self.filepath.open("r", encoding="utf-8") as file:
                data = json.load(file)
            if not isinstance(data, dict):
                raise DataCorruptedError(
                    str(self.filepath), "Struktur akar JSON harus objek."
                )

            normalized: dict[str, list[Any]] = {}
            for section in _SECTIONS:
                section_data = data.get(section, [])
                if not isinstance(section_data, list):
                    raise DataCorruptedError(
                        str(self.filepath),
                        f"Bagian '{section}' pada JSON harus berupa list.",
                    )
                normalized[section] = section_data
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise DataCorruptedError(str(self.filepath), str(exc)) from exc
        except OSError as exc:
            raise StorageError(
                f"Gagal membaca berkas '{self.filepath}': {exc}"
            ) from exc
        else:
            return normalized

    def backup_corrupted(self) -> Path | None:
        """Memindahkan berkas rusak ke nama cadangan agar tidak tertimpa.

        Returns:
            Path berkas cadangan, atau None jika berkas asal tidak ada.

        Raises:
            StorageError: Jika berkas gagal dipindahkan.
        """
        if not self.filepath.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_path = self.filepath.with_name(
            f"{self.filepath.name}.corrupt-{stamp}"
        )
        try:
            self.filepath.replace(backup_path)
        except OSError as exc:
            raise StorageError(
                f"Gagal mengamankan berkas rusak '{self.filepath}': {exc}"
            ) from exc
        return backup_path
