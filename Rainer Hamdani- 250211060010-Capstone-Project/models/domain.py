"""Implementasi entitas domain konkret, relasi objek, dan enkapsulasi."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from exceptions.custom_exceptions import (
    InsufficientBalanceError,
    InsufficientStockError,
    InvalidCardError,
    InvalidDiscountError,
    InvalidEmailError,
    InvalidPriceError,
    InvalidQuantityError,
    InvalidStockError,
    OrderError,
    PaymentFailedError,
    ValidationError,
)
from models.base import (
    PaymentGateway,
    is_valid_int,
    is_valid_number,
    require_amount,
    require_non_empty_str,
)

_DOMAIN_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9_%+-]+(?:\.[A-Za-z0-9_%+-]+)*"
    rf"@(?:{_DOMAIN_LABEL}\.)+[A-Za-z]{{2,}}"
)


class CreditCardPayment(PaymentGateway):
    """Implementasi pembayaran Kartu Kredit dengan validasi limit."""

    FEE_RATE: float = 0.02  # Biaya admin kartu kredit 2%

    def __init__(
        self,
        card_number: str,
        card_holder: str,
        credit_limit: float,
        provider_name: str = "Credit Card (Visa/Mastercard)",
    ) -> None:
        super().__init__(
            provider_name=provider_name,
            transaction_fee_rate=self.FEE_RATE,
        )
        if not isinstance(card_number, str):
            raise InvalidCardError("Nomor kartu kredit harus berupa teks.")

        cleaned_number = card_number.replace("-", "").replace(" ", "")
        if not self.validate_card_number(cleaned_number):
            raise InvalidCardError(
                "Nomor kartu kredit harus terdiri dari tepat 16 digit angka."
            )

        holder = require_non_empty_str(card_holder, "Nama pemegang kartu")

        self.__card_number: str = cleaned_number
        self.__card_holder: str = holder
        self.__credit_limit: float = 0.0
        self.__used_limit: float = 0.0
        self.credit_limit = credit_limit

    @property
    def card_holder(self) -> str:
        """Getter nama pemegang kartu."""
        return self.__card_holder

    @property
    def credit_limit(self) -> float:
        """Getter batas limit kartu kredit yang terenkapsulasi."""
        return self.__credit_limit

    @credit_limit.setter
    def credit_limit(self, value: float) -> None:
        """Setter limit kartu kredit dengan validasi anti nilai negatif."""
        new_limit = round(
            require_amount(value, "Limit kartu kredit", allow_zero=True), 2
        )
        if new_limit < self.__used_limit:
            raise PaymentFailedError(
                "Limit kartu baru tidak boleh lebih kecil dari limit terpakai."
            )
        self.__credit_limit = new_limit

    @property
    def remaining_limit(self) -> float:
        """Mengembalikan sisa limit kartu kredit yang tersedia."""
        return round(self.__credit_limit - self.__used_limit, 2)

    @staticmethod
    def validate_card_number(card_number: str) -> bool:
        """Memvalidasi format nomor kartu kredit (16 digit numerik)."""
        return (
            isinstance(card_number, str)
            and card_number.isdigit()
            and len(card_number) == 16
        )

    def get_masked_card(self) -> str:
        """Menyembunyikan 12 digit awal kartu demi keamanan tampilan."""
        return f"****-****-****-{self.__card_number[-4:]}"

    def process_payment(self, amount: float) -> bool:
        """Memproses pembayaran kartu kredit beserta biaya admin 2%."""
        value = require_amount(amount, "Nominal pembayaran")

        total_charge = round(value + self.calculate_fee(value), 2)
        if total_charge > self.remaining_limit:
            raise PaymentFailedError(
                f"Limit kartu {self.get_masked_card()} tidak cukup "
                f"(tagihan+biaya: Rp{total_charge:,.2f}, "
                f"sisa limit: Rp{self.remaining_limit:,.2f})."
            )

        self.__used_limit = round(self.__used_limit + total_charge, 2)
        self._register_charge(value)
        return True

    def refund_payment(self, amount: float) -> None:
        """Mengembalikan limit terpakai jika terjadi rollback transaksi."""
        super().refund_payment(amount)
        value = float(amount)
        total_charge = round(value + self.calculate_fee(value), 2)
        self.__used_limit = max(
            0.0, round(self.__used_limit - total_charge, 2)
        )


class EWalletPayment(PaymentGateway):
    """Implementasi pembayaran dompet digital dengan proteksi saldo."""

    def __init__(
        self,
        provider_name: str,
        phone_number: str,
        balance: float,
    ) -> None:
        clean_provider = require_non_empty_str(
            provider_name, "Nama penyedia e-wallet"
        )
        super().__init__(
            provider_name=f"E-Wallet ({clean_provider})",
            transaction_fee_rate=0.0,
        )
        if not isinstance(phone_number, str):
            raise ValidationError("Nomor HP e-wallet harus berupa teks.")

        cleaned_phone = (
            phone_number.strip().replace("-", "").replace(" ", "")
        )
        if not self.validate_phone_number(cleaned_phone):
            raise ValidationError(
                "Nomor HP e-wallet tidak valid (harus 10-15 digit angka)."
            )

        self.__phone_number: str = cleaned_phone
        self.__balance: float = 0.0
        self.balance = balance

    @property
    def phone_number(self) -> str:
        """Getter nomor telepon terdaftar di e-wallet."""
        return self.__phone_number

    @property
    def balance(self) -> float:
        """Getter saldo e-wallet yang terenkapsulasi."""
        return self.__balance

    @balance.setter
    def balance(self, value: float) -> None:
        """Setter saldo dengan validasi anti nilai negatif."""
        self.__balance = round(
            require_amount(value, "Saldo e-wallet", allow_zero=True), 2
        )

    @staticmethod
    def validate_phone_number(phone_number: str) -> bool:
        """Memvalidasi nomor HP e-wallet (10-15 digit, boleh diawali '+')."""
        if not isinstance(phone_number, str) or not phone_number:
            return False
        digits = (
            phone_number[1:] if phone_number.startswith("+") else phone_number
        )
        return digits.isdigit() and 10 <= len(digits) <= 15

    def top_up(self, amount: float) -> None:
        """Menambah saldo e-wallet secara tervalidasi."""
        value = require_amount(amount, "Nominal top-up")
        self.__balance = round(self.__balance + value, 2)

    def process_payment(self, amount: float) -> bool:
        """Memotong saldo e-wallet jika nominal tagihan mencukupi."""
        value = require_amount(amount, "Nominal pembayaran")
        if value > self.__balance:
            raise InsufficientBalanceError(
                required=value, available=self.__balance
            )

        self.__balance = round(self.__balance - value, 2)
        self._register_charge(value)
        return True

    def refund_payment(self, amount: float) -> None:
        """Mengembalikan saldo e-wallet jika terjadi rollback transaksi."""
        super().refund_payment(amount)
        self.__balance = round(self.__balance + float(amount), 2)


class Product:
    """Representasi produk inventaris dengan enkapsulasi harga dan stok."""

    LOW_STOCK_THRESHOLD: int = 5

    def __init__(
        self,
        product_id: str,
        name: str,
        price: float,
        stock: int,
        category: str = "Umum",
    ) -> None:
        self.__product_id: str = require_non_empty_str(
            product_id, "ID produk"
        ).upper()
        self.__name: str = require_non_empty_str(name, "Nama produk")
        self.__category: str = require_non_empty_str(
            category, "Kategori produk"
        )
        self.__price: float = 0.0
        self.__stock: int = 0

        # Memicu validasi Setter sejak instansiasi awal
        self.price = price
        self.stock = stock

    @property
    def product_id(self) -> str:
        """Getter ID unik produk (read-only)."""
        return self.__product_id

    @property
    def name(self) -> str:
        """Getter nama produk."""
        return self.__name

    @property
    def category(self) -> str:
        """Getter kategori produk."""
        return self.__category

    @category.setter
    def category(self, value: str) -> None:
        """Setter kategori produk dengan validasi non-kosong."""
        self.__category = require_non_empty_str(value, "Kategori produk")

    @property
    def price(self) -> float:
        """Getter harga produk yang terenkapsulasi."""
        return self.__price

    @price.setter
    def price(self, value: float) -> None:
        """Setter harga produk: menolak angka negatif atau non-numerik."""
        if not is_valid_number(value) or value < 0:
            raise InvalidPriceError(value)
        self.__price = round(float(value), 2)

    @property
    def stock(self) -> int:
        """Getter jumlah stok tersedia yang terenkapsulasi."""
        return self.__stock

    @stock.setter
    def stock(self, value: int) -> None:
        """Setter stok produk: menolak bilangan negatif atau non-integer."""
        if not is_valid_int(value) or value < 0:
            raise InvalidStockError(value)
        self.__stock = value

    @property
    def is_low_stock(self) -> bool:
        """True jika stok berada pada atau di bawah ambang stok menipis."""
        return self.__stock <= self.LOW_STOCK_THRESHOLD

    def reduce_stock(self, quantity: int) -> None:
        """Mengurangi stok saat pesanan diproses."""
        if not is_valid_int(quantity) or quantity <= 0:
            raise InvalidQuantityError(quantity)
        if quantity > self.__stock:
            raise InsufficientStockError(
                product_name=self.__name,
                requested=quantity,
                available=self.__stock,
            )
        self.__stock -= quantity

    def restore_stock(self, quantity: int) -> None:
        """Mengembalikan stok (digunakan untuk mekanisme rollback)."""
        if not is_valid_int(quantity) or quantity <= 0:
            raise InvalidQuantityError(quantity)
        self.__stock += quantity

    @classmethod
    def create_discounted_product(
        cls,
        product_id: str,
        name: str,
        original_price: float,
        discount_percent: float,
        stock: int,
        category: str = "Promo",
    ) -> Product:
        """Factory method untuk membuat objek Product dengan harga diskon."""
        if not is_valid_number(original_price) or original_price < 0:
            raise InvalidPriceError(original_price)
        if not is_valid_number(discount_percent) or not (
            1 <= discount_percent <= 99
        ):
            raise InvalidDiscountError(discount_percent)

        clean_name = require_non_empty_str(name, "Nama produk")
        discounted_price = round(
            float(original_price) * (1 - float(discount_percent) / 100), 2
        )
        promo_name = f"{clean_name} (Diskon {discount_percent:g}%)"
        return cls(
            product_id=product_id,
            name=promo_name,
            price=discounted_price,
            stock=stock,
            category=category,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Product:
        """Merekonstruksi objek Product dari struktur dictionary JSON."""
        if not isinstance(data, dict):
            raise ValidationError("Data produk harus berupa objek dictionary.")
        raw_stock = data["stock"]
        if not is_valid_int(raw_stock):
            raise InvalidStockError(raw_stock)
        raw_price = data["price"]
        if not is_valid_number(raw_price):
            raise InvalidPriceError(raw_price)

        return cls(
            product_id=data["product_id"],
            name=data["name"],
            price=float(raw_price),
            stock=raw_stock,
            category=data.get("category", "Umum"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Menserialisasi status internal Product ke dictionary."""
        return {
            "product_id": self.__product_id,
            "name": self.__name,
            "price": self.__price,
            "stock": self.__stock,
            "category": self.__category,
        }

    def __str__(self) -> str:
        return (
            f"[{self.__product_id}] {self.__name} | "
            f"Rp{self.__price:,.2f} | Stok: {self.__stock} "
            f"({self.__category})"
        )


class Customer:
    """Representasi data pelanggan dengan validasi email terenkapsulasi."""

    def __init__(self, customer_id: str, name: str, email: str) -> None:
        self.__customer_id: str = require_non_empty_str(
            customer_id, "ID pelanggan"
        ).upper()
        self.__name: str = require_non_empty_str(name, "Nama pelanggan")
        self.__email: str = ""
        self.email = email

    @property
    def customer_id(self) -> str:
        """Getter ID unik pelanggan (read-only)."""
        return self.__customer_id

    @property
    def name(self) -> str:
        """Getter nama lengkap pelanggan."""
        return self.__name

    @property
    def email(self) -> str:
        """Getter alamat email pelanggan."""
        return self.__email

    @email.setter
    def email(self, value: str) -> None:
        """Setter email dengan validasi pola alamat email standar."""
        if not isinstance(value, str):
            raise InvalidEmailError(value)
        cleaned = value.strip()
        if not _EMAIL_PATTERN.fullmatch(cleaned):
            raise InvalidEmailError(value)
        self.__email = cleaned

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Customer:
        """Merekonstruksi objek Customer dari dictionary JSON."""
        if not isinstance(data, dict):
            raise ValidationError(
                "Data pelanggan harus berupa objek dictionary."
            )
        return cls(
            customer_id=data["customer_id"],
            name=data["name"],
            email=data["email"],
        )

    def to_dict(self) -> dict[str, Any]:
        """Menserialisasi data pelanggan ke dictionary."""
        return {
            "customer_id": self.__customer_id,
            "name": self.__name,
            "email": self.__email,
        }

    def __str__(self) -> str:
        return f"[{self.__customer_id}] {self.__name} <{self.__email}>"


class OrderItem:
    """Komponen item pesanan (bagian dari relasi Composition milik Order).

    Memegang referensi Product (Aggregation) dan mengunci harga satuan
    saat transaksi dibuat.
    """

    def __init__(
        self,
        product: Product,
        quantity: int,
        unit_price: float | None = None,
    ) -> None:
        if not isinstance(product, Product):
            raise ValidationError("Item pesanan harus merujuk objek Product.")
        if not is_valid_int(quantity) or quantity <= 0:
            raise InvalidQuantityError(quantity)

        if unit_price is None:
            resolved_price = product.price
        else:
            if not is_valid_number(unit_price) or unit_price < 0:
                raise InvalidPriceError(unit_price)
            resolved_price = round(float(unit_price), 2)

        self.__product: Product = product
        self.__quantity: int = quantity
        self.__unit_price: float = resolved_price

    @property
    def product(self) -> Product:
        """Getter referensi objek Product (Aggregation, read-only)."""
        return self.__product

    @property
    def quantity(self) -> int:
        """Getter jumlah unit produk yang dipesan."""
        return self.__quantity

    @property
    def unit_price(self) -> float:
        """Getter harga satuan saat transaksi dicatat."""
        return self.__unit_price

    def get_subtotal(self) -> float:
        """Menghitung subtotal baris item (harga satuan x kuantitas)."""
        return round(self.__unit_price * self.__quantity, 2)

    def to_dict(self) -> dict[str, Any]:
        """Menserialisasi item pesanan ke dictionary."""
        return {
            "product_id": self.__product.product_id,
            "product_name": self.__product.name,
            "quantity": self.__quantity,
            "unit_price": self.__unit_price,
            "subtotal": self.get_subtotal(),
        }


class Order:
    """Entitas pesanan utama yang menggabungkan Composition dan Aggregation.

    - Composition: Menginstansiasi dan mengelola daftar `OrderItem` secara
      internal di dalam konstruktor.
    - Aggregation: Memegang referensi `Customer` yang dibuat di luar kelas
      `Order`, serta referensi `Product` (melalui `OrderItem`) yang juga
      dibuat di luar `Order`.

    Status pesanan mengikuti aturan transisi `ALLOWED_TRANSITIONS`.
    """

    DEFAULT_TAX_RATE: float = 0.11  # PPN standar 11%
    ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
        "PENDING": frozenset({"PROCESSING", "PAID", "FAILED", "CANCELLED"}),
        "PROCESSING": frozenset({"PAID", "FAILED", "CANCELLED"}),
        "PAID": frozenset({"CANCELLED"}),
        "FAILED": frozenset(),
        "CANCELLED": frozenset(),
    }
    VALID_STATUSES: frozenset[str] = frozenset(ALLOWED_TRANSITIONS)

    def __init__(
        self,
        order_id: str,
        customer: Customer,
        raw_items: list[tuple[Product, int]] | None = None,
        status: str = "PENDING",
        payment_method: str = "-",
        payment_fee: float = 0.0,
        created_at: str | None = None,
    ) -> None:
        if not isinstance(customer, Customer):
            raise OrderError("Pesanan harus memiliki objek Customer valid.")

        self.__order_id: str = require_non_empty_str(order_id, "ID pesanan")
        self.__customer: Customer = customer  # Aggregation ke Customer
        self.__items: list[OrderItem] = []  # Composition ke OrderItem
        self.__status: str = self._normalize_status(status)
        self.__payment_method: str = "-"
        self.__payment_fee: float = 0.0
        self.__created_at: str = (
            created_at.strip()
            if isinstance(created_at, str) and created_at.strip()
            else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )

        self.payment_method = payment_method
        self.payment_fee = payment_fee

        # Composition: objek OrderItem dibuat di dalam konstruktor
        if raw_items:
            for product, quantity in raw_items:
                self.add_item(product=product, quantity=quantity)

    @classmethod
    def _normalize_status(cls, value: str) -> str:
        """Memvalidasi dan menormalkan teks status pesanan."""
        if not isinstance(value, str):
            raise OrderError(f"Status pesanan tidak valid: {value!r}.")
        normalized = value.strip().upper()
        if normalized not in cls.VALID_STATUSES:
            raise OrderError(
                f"Status pesanan '{value}' tidak dikenal. "
                f"Pilihan valid: {sorted(cls.VALID_STATUSES)}."
            )
        return normalized

    @property
    def order_id(self) -> str:
        """Getter ID unik pesanan."""
        return self.__order_id

    @property
    def customer(self) -> Customer:
        """Getter referensi objek Customer (Aggregation, read-only)."""
        return self.__customer

    @property
    def status(self) -> str:
        """Getter status pesanan yang terenkapsulasi."""
        return self.__status

    @status.setter
    def status(self, value: str) -> None:
        """Setter status pesanan: hanya mengizinkan transisi yang sah."""
        normalized = self._normalize_status(value)
        if normalized == self.__status:
            return
        if normalized not in self.ALLOWED_TRANSITIONS[self.__status]:
            raise OrderError(
                f"Transisi status {self.__status} -> {normalized} "
                "tidak diizinkan."
            )
        self.__status = normalized

    @property
    def payment_method(self) -> str:
        """Getter nama metode pembayaran pesanan."""
        return self.__payment_method

    @payment_method.setter
    def payment_method(self, value: str) -> None:
        """Setter metode pembayaran dengan validasi non-kosong."""
        self.__payment_method = require_non_empty_str(
            value, "Metode pembayaran"
        )

    @property
    def payment_fee(self) -> float:
        """Getter biaya administrasi gateway pembayaran."""
        return self.__payment_fee

    @payment_fee.setter
    def payment_fee(self, value: float) -> None:
        """Setter biaya administrasi: menolak angka negatif/non-numerik."""
        if not is_valid_number(value) or value < 0:
            raise InvalidPriceError(value)
        self.__payment_fee = round(float(value), 2)

    @property
    def created_at(self) -> str:
        """Getter stempel waktu pembuatan pesanan (read-only)."""
        return self.__created_at

    @property
    def items(self) -> list[OrderItem]:
        """Mengembalikan salinan daftar OrderItem (Composition)."""
        return list(self.__items)

    @property
    def products(self) -> list[Product]:
        """Mengembalikan produk unik yang dirujuk item (Aggregation)."""
        unique: list[Product] = []
        for item in self.__items:
            if item.product not in unique:
                unique.append(item.product)
        return unique

    def add_item(
        self,
        product: Product,
        quantity: int,
        unit_price: float | None = None,
    ) -> None:
        """Membuat dan menambahkan OrderItem baru secara internal."""
        if self.__status not in {"PENDING", "PROCESSING"}:
            raise OrderError(
                f"Tidak dapat menambahkan item ke pesanan berstatus "
                f"'{self.__status}'."
            )
        self.__items.append(
            OrderItem(
                product=product, quantity=quantity, unit_price=unit_price
            )
        )

    def calculate_subtotal(self) -> float:
        """Menjumlahkan seluruh subtotal OrderItem."""
        return round(sum(item.get_subtotal() for item in self.__items), 2)

    @staticmethod
    def calculate_tax(
        amount: float, tax_rate: float = DEFAULT_TAX_RATE
    ) -> float:
        """Fungsi utilitas statis untuk menghitung pajak transaksi (PPN)."""
        if not is_valid_number(amount) or amount < 0:
            raise InvalidPriceError(amount)
        if not is_valid_number(tax_rate) or not (0.0 <= tax_rate <= 1.0):
            raise ValidationError(
                "Tarif pajak harus berupa angka pada rentang 0.0 hingga 1.0."
            )
        return round(float(amount) * float(tax_rate), 2)

    def calculate_total(self, tax_rate: float = DEFAULT_TAX_RATE) -> float:
        """Menghitung total tagihan (subtotal + PPN)."""
        subtotal = self.calculate_subtotal()
        tax = self.calculate_tax(subtotal, tax_rate)
        return round(subtotal + tax, 2)

    def calculate_grand_total(
        self, tax_rate: float = DEFAULT_TAX_RATE
    ) -> float:
        """Menghitung total akhir termasuk biaya admin penyedia pembayaran."""
        return round(self.calculate_total(tax_rate) + self.__payment_fee, 2)

    def to_dict(self) -> dict[str, Any]:
        """Menserialisasi pesanan dan seluruh item ke dictionary JSON."""
        subtotal = self.calculate_subtotal()
        tax = self.calculate_tax(subtotal)
        return {
            "order_id": self.__order_id,
            "customer_id": self.__customer.customer_id,
            "status": self.__status,
            "payment_method": self.__payment_method,
            "payment_fee": self.__payment_fee,
            "created_at": self.__created_at,
            "subtotal": subtotal,
            "tax": tax,
            "grand_total": self.calculate_grand_total(),
            "items": [item.to_dict() for item in self.__items],
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        customers_map: dict[str, Customer],
        products_map: dict[str, Product],
    ) -> Order:
        """Merekonstruksi Order beserta relasi Aggregation & Composition."""
        if not isinstance(data, dict):
            raise OrderError("Data pesanan harus berupa objek dictionary.")

        customer_id = data["customer_id"]
        if customer_id not in customers_map:
            raise OrderError(
                f"Referensi pelanggan '{customer_id}' pada pesanan "
                f"'{data.get('order_id', '?')}' tidak ditemukan."
            )

        raw_items = data.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            raise OrderError(
                f"Pesanan '{data.get('order_id', '?')}' harus memiliki "
                "minimal satu item."
            )

        target_status = cls._normalize_status(data.get("status", "PAID"))
        order = cls(
            order_id=data["order_id"],
            customer=customers_map[customer_id],
            status="PENDING",
            payment_method=data.get("payment_method", "-"),
            payment_fee=data.get("payment_fee", 0.0),
            created_at=data.get("created_at"),
        )
        for item_data in raw_items:
            if not isinstance(item_data, dict):
                raise OrderError("Setiap elemen item harus berupa dictionary.")
            prod_id = item_data["product_id"]
            if prod_id not in products_map:
                raise OrderError(
                    f"Referensi produk '{prod_id}' pada pesanan "
                    f"'{order.order_id}' tidak ditemukan."
                )
            order.add_item(
                product=products_map[prod_id],
                quantity=item_data["quantity"],
                unit_price=item_data["unit_price"],
            )
        order.status = target_status
        return order
