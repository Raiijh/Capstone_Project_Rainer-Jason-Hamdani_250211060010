"""Definisi hirarki Custom Exception untuk aplikasi E-Commerce."""

from __future__ import annotations

import math


def _format_currency(value: object) -> str:
    """Memformat angka mata uang secara aman tanpa memicu error format."""
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    ):
        return f"Rp{value:,.2f}"
    return repr(value)


class ECommerceError(Exception):
    """Kelas induk untuk seluruh eksepsi domain E-Commerce."""

    def __init__(self, message: str, error_code: str = "ECOM-000") -> None:
        self.error_code: str = error_code
        super().__init__(f"[{error_code}] {message}")


class ValidationError(ECommerceError):
    """Kesalahan validasi atribut atau masukan pengguna."""

    def __init__(self, message: str, error_code: str = "VAL-000") -> None:
        super().__init__(message, error_code)


class InvalidPriceError(ValidationError):
    """Dipicu jika nilai harga atau biaya negatif atau bukan angka valid."""

    def __init__(self, price: object) -> None:
        super().__init__(
            f"Nilai harga/biaya tidak valid: {_format_currency(price)}. "
            "Harus angka berhingga >= 0.",
            error_code="VAL-001",
        )


class InvalidStockError(ValidationError):
    """Dipicu jika nilai stok produk negatif atau bukan integer."""

    def __init__(self, stock: object) -> None:
        super().__init__(
            f"Stok produk tidak valid: {stock!r}. Harus integer >= 0.",
            error_code="VAL-002",
        )


class InvalidQuantityError(ValidationError):
    """Dipicu jika jumlah item pesanan bukan integer atau <= 0."""

    def __init__(self, quantity: object) -> None:
        super().__init__(
            f"Kuantitas pesanan tidak valid: {quantity!r}. "
            "Harus integer >= 1.",
            error_code="VAL-003",
        )


class InvalidEmailError(ValidationError):
    """Dipicu jika format alamat email pelanggan tidak valid."""

    def __init__(self, email: object) -> None:
        super().__init__(
            f"Format email tidak valid: {email!r}.",
            error_code="VAL-004",
        )


class InvalidDiscountError(ValidationError):
    """Dipicu jika persentase diskon berada di luar rentang 1% - 99%."""

    def __init__(self, discount: object) -> None:
        super().__init__(
            f"Persentase diskon tidak valid: {discount!r}. "
            "Rentang yang diizinkan: 1% hingga 99%.",
            error_code="VAL-005",
        )


class InvalidAmountError(ValidationError):
    """Dipicu jika nominal uang bukan angka berhingga atau melanggar batas."""

    def __init__(self, field_name: str, value: object, rule: str) -> None:
        super().__init__(
            f"{field_name} tidak valid: {_format_currency(value)}. "
            f"Harus angka berhingga {rule}.",
            error_code="VAL-006",
        )


class InventoryError(ECommerceError):
    """Kesalahan operasional terkait inventaris produk."""

    def __init__(self, message: str, error_code: str = "INV-000") -> None:
        super().__init__(message, error_code)


class ProductNotFoundError(InventoryError):
    """Dipicu jika ID produk tidak ditemukan dalam inventaris."""

    def __init__(self, product_id: str) -> None:
        super().__init__(
            f"Produk dengan ID '{product_id}' tidak ditemukan.",
            error_code="INV-001",
        )


class InsufficientStockError(InventoryError):
    """Dipicu jika jumlah pembelian melebihi stok yang tersedia."""

    def __init__(
        self, product_name: str, requested: int, available: int
    ) -> None:
        super().__init__(
            f"Stok '{product_name}' tidak mencukupi "
            f"(diminta: {requested}, tersedia: {available}).",
            error_code="INV-002",
        )


class DuplicateProductError(InventoryError):
    """Dipicu jika mencoba menambahkan ID produk yang sudah ada."""

    def __init__(self, product_id: str) -> None:
        super().__init__(
            f"Produk dengan ID '{product_id}' sudah terdaftar.",
            error_code="INV-003",
        )


class PaymentError(ECommerceError):
    """Kesalahan selama verifikasi atau pemrosesan pembayaran."""

    def __init__(self, message: str, error_code: str = "PAY-000") -> None:
        super().__init__(message, error_code)


class PaymentFailedError(PaymentError):
    """Dipicu jika gateway pembayaran menolak transaksi."""

    def __init__(self, reason: str) -> None:
        super().__init__(
            f"Pembayaran ditolak: {reason}",
            error_code="PAY-001",
        )


class InsufficientBalanceError(PaymentError):
    """Dipicu jika saldo e-wallet lebih kecil dari nominal tagihan."""

    def __init__(self, required: float, available: float) -> None:
        super().__init__(
            "Saldo e-wallet kurang "
            f"(tagihan: {_format_currency(required)}, "
            f"saldo: {_format_currency(available)}).",
            error_code="PAY-002",
        )


class InvalidCardError(PaymentError):
    """Dipicu jika nomor kartu kredit tidak memenuhi format 16 digit."""

    def __init__(self, detail: str = "Nomor kartu harus 16 digit.") -> None:
        super().__init__(detail, error_code="PAY-003")


class OrderError(ECommerceError):
    """Kesalahan pada pembuatan atau pemrosesan pesanan."""

    def __init__(self, message: str, error_code: str = "ORD-000") -> None:
        super().__init__(message, error_code)


class CustomerNotFoundError(OrderError):
    """Dipicu jika ID pelanggan tidak terdaftar di sistem."""

    def __init__(self, customer_id: str) -> None:
        super().__init__(
            f"Pelanggan dengan ID '{customer_id}' tidak ditemukan.",
            error_code="ORD-001",
        )


class EmptyOrderError(OrderError):
    """Dipicu jika proses checkout dijalankan tanpa item belanja."""

    def __init__(self) -> None:
        super().__init__(
            "Pesanan tidak dapat diproses karena keranjang belanja kosong.",
            error_code="ORD-002",
        )


class DuplicateCustomerError(OrderError):
    """Dipicu jika mencoba mendaftarkan ID pelanggan yang sudah ada."""

    def __init__(self, customer_id: str) -> None:
        super().__init__(
            f"Pelanggan dengan ID '{customer_id}' sudah terdaftar.",
            error_code="ORD-003",
        )


class StorageError(ECommerceError):
    """Kesalahan saat membaca atau menulis berkas persistensi."""

    def __init__(self, message: str, error_code: str = "STR-000") -> None:
        super().__init__(message, error_code)


class DataCorruptedError(StorageError):
    """Dipicu jika berkas JSON tidak valid atau strukturnya rusak."""

    def __init__(self, filepath: str, detail: str) -> None:
        super().__init__(
            f"Berkas data '{filepath}' rusak/tidak valid: {detail}",
            error_code="STR-001",
        )
