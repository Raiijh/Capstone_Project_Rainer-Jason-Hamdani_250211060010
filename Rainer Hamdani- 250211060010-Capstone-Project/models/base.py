"""Deklarasi kelas induk abstrak (ABC) dan utilitas validasi bersama."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import TypeGuard

from exceptions.custom_exceptions import (
    InvalidAmountError,
    PaymentFailedError,
    ValidationError,
)


def is_valid_number(value: object) -> TypeGuard[int | float]:
    """Memeriksa apakah nilai berupa angka berhingga (bukan bool)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def is_valid_int(value: object) -> TypeGuard[int]:
    """Memeriksa apakah nilai berupa integer murni (bukan bool)."""
    return isinstance(value, int) and not isinstance(value, bool)


def require_non_empty_str(value: object, field_name: str) -> str:
    """Memastikan string masukan tidak kosong atau hanya berisi spasi."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} tidak boleh kosong.")
    return value.strip()


def require_amount(
    value: object, field_name: str, *, allow_zero: bool = False
) -> float:
    """Memvalidasi nominal uang dan mengembalikannya sebagai float.

    Args:
        value: Nilai yang diperiksa.
        field_name: Nama bidang untuk pesan kesalahan.
        allow_zero: Jika True, nilai 0 diterima (aturan >= 0). Jika False,
            nilai harus lebih dari 0.

    Raises:
        InvalidAmountError: Jika nilai bukan angka berhingga atau
            melanggar batas minimum.
    """
    rule = ">= 0" if allow_zero else "> 0"
    if not is_valid_number(value):
        raise InvalidAmountError(field_name, value, rule)
    number = float(value)
    if number < 0 or (number == 0 and not allow_zero):
        raise InvalidAmountError(field_name, value, rule)
    return number


class PaymentGateway(ABC):
    """Kontrak antarmuka abstrak untuk seluruh metode pembayaran.

    Setiap kelas turunan konkret wajib meng-override metode
    `process_payment(amount: float) -> bool` dan memanggil
    `_register_charge(amount)` setelah dana berhasil ditagih, supaya
    pengembalian dana (`refund_payment`) hanya bisa dilakukan atas dana
    yang benar-benar pernah ditagih.
    """

    def __init__(
        self, provider_name: str, transaction_fee_rate: float = 0.0
    ) -> None:
        clean_name = require_non_empty_str(
            provider_name, "Nama penyedia pembayaran"
        )
        if not is_valid_number(transaction_fee_rate) or not (
            0.0 <= transaction_fee_rate < 1.0
        ):
            raise ValidationError(
                "Tarif biaya transaksi harus berada pada rentang 0.0 - <1.0."
            )

        self.__provider_name: str = clean_name
        self.__transaction_fee_rate: float = float(transaction_fee_rate)
        self.__captured_amount: float = 0.0

    @property
    def provider_name(self) -> str:
        """Mengembalikan nama penyedia layanan pembayaran."""
        return self.__provider_name

    @property
    def transaction_fee_rate(self) -> float:
        """Mengembalikan persentase biaya layanan transaksi."""
        return self.__transaction_fee_rate

    @property
    def captured_amount(self) -> float:
        """Mengembalikan total nominal tagihan yang sudah berhasil ditagih."""
        return self.__captured_amount

    def calculate_fee(self, amount: float) -> float:
        """Menghitung biaya administrasi berdasarkan tarif penyedia."""
        value = require_amount(
            amount, "Nominal perhitungan biaya admin", allow_zero=True
        )
        return round(value * self.__transaction_fee_rate, 2)

    def get_provider_info(self) -> str:
        """Mengembalikan ringkasan informasi penyedia pembayaran."""
        fee_pct = self.__transaction_fee_rate * 100
        return f"{self.__provider_name} (Biaya admin: {fee_pct:.1f}%)"

    def _register_charge(self, amount: float) -> None:
        """Mencatat nominal tagihan yang berhasil ditagih (untuk turunan)."""
        value = require_amount(amount, "Nominal tagihan tercatat")
        self.__captured_amount = round(self.__captured_amount + value, 2)

    def refund_payment(self, amount: float) -> None:
        """Mengurangi catatan dana tertagih saat pembayaran di-rollback.

        Turunan wajib memanggil `super().refund_payment(amount)` lebih
        dulu, lalu memulihkan saldo atau limit miliknya sendiri.

        Raises:
            InvalidAmountError: Jika nominal tidak valid.
            PaymentFailedError: Jika nominal melebihi dana yang pernah
                ditagih oleh gateway ini.
        """
        value = round(require_amount(amount, "Nominal pengembalian dana"), 2)
        if value > self.__captured_amount:
            raise PaymentFailedError(
                "Nominal pengembalian melebihi dana yang pernah ditagih."
            )
        self.__captured_amount = round(self.__captured_amount - value, 2)

    @abstractmethod
    def process_payment(self, amount: float) -> bool:
        """Memproses pembayaran sejumlah `amount`.

        Args:
            amount: Nominal pembayaran sebelum biaya admin penyedia.

        Returns:
            True jika transaksi berhasil diverifikasi dan disetujui.
        """
