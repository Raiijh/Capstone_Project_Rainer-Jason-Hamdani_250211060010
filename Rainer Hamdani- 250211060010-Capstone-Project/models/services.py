"""Service layer untuk orkestrasi inventaris, pesanan, dan checkout."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from exceptions.custom_exceptions import (
    CustomerNotFoundError,
    DataCorruptedError,
    DuplicateCustomerError,
    DuplicateProductError,
    EmptyOrderError,
    InvalidQuantityError,
    InventoryError,
    OrderError,
    PaymentError,
    PaymentFailedError,
    ProductNotFoundError,
    StorageError,
    ValidationError,
)
from models.base import PaymentGateway, is_valid_int
from models.domain import Customer, Order, Product
from storage.persistence import DataStorage

MAX_PERSISTED_LOGS: int = 200


class ECommerceService:
    """Mengelola alur bisnis utama E-Commerce dan persistensi data."""

    def __init__(self, storage: DataStorage | None = None) -> None:
        self.__storage: DataStorage = storage or DataStorage()
        self.__products: dict[str, Product] = {}
        self.__customers: dict[str, Customer] = {}
        self.__orders: list[Order] = []
        self.__transaction_logs: list[str] = []

    @property
    def storage(self) -> DataStorage:
        """Getter objek DataStorage yang terenkapsulasi (read-only)."""
        return self.__storage

    @property
    def products(self) -> dict[str, Product]:
        """Mengembalikan salinan peta produk yang terenkapsulasi."""
        return dict(self.__products)

    @property
    def customers(self) -> dict[str, Customer]:
        """Mengembalikan salinan peta pelanggan yang terenkapsulasi."""
        return dict(self.__customers)

    @property
    def orders(self) -> list[Order]:
        """Mengembalikan salinan daftar pesanan yang terenkapsulasi."""
        return list(self.__orders)

    @property
    def transaction_logs(self) -> list[str]:
        """Mengembalikan salinan daftar log transaksi yang terenkapsulasi."""
        return list(self.__transaction_logs)

    def truncate_logs(self, target_length: int) -> None:
        """Memangkas log transaksi hingga `target_length` entri awal."""
        if not is_valid_int(target_length) or target_length < 0:
            raise ValidationError("Panjang target log tidak valid.")
        del self.__transaction_logs[target_length:]

    # ------------------------------------------------------------------
    # Inventaris & pelanggan
    # ------------------------------------------------------------------
    def add_product(self, product: Product, persist: bool = False) -> None:
        """Mendaftarkan produk baru ke inventaris.

        Jika `persist` True dan penyimpanan gagal, pendaftaran dibatalkan
        supaya memori dan berkas tetap sinkron.
        """
        if not isinstance(product, Product):
            raise ValidationError("Objek yang ditambahkan harus Product.")
        if product.product_id in self.__products:
            raise DuplicateProductError(product.product_id)
        self.__products[product.product_id] = product
        if persist:
            try:
                self.save_all()
            except StorageError:
                del self.__products[product.product_id]
                raise

    def get_product(self, product_id: str) -> Product:
        """Mengambil objek Product berdasarkan ID."""
        if not isinstance(product_id, str) or not product_id.strip():
            raise ProductNotFoundError(str(product_id))
        key = product_id.strip().upper()
        if key not in self.__products:
            raise ProductNotFoundError(key)
        return self.__products[key]

    def register_customer(
        self, customer: Customer, persist: bool = False
    ) -> None:
        """Mendaftarkan pelanggan baru ke sistem.

        Jika `persist` True dan penyimpanan gagal, pendaftaran dibatalkan.
        """
        if not isinstance(customer, Customer):
            raise ValidationError("Objek yang didaftarkan harus Customer.")
        if customer.customer_id in self.__customers:
            raise DuplicateCustomerError(customer.customer_id)
        self.__customers[customer.customer_id] = customer
        if persist:
            try:
                self.save_all()
            except StorageError:
                del self.__customers[customer.customer_id]
                raise

    def get_customer(self, customer_id: str) -> Customer:
        """Mengambil objek Customer berdasarkan ID."""
        if not isinstance(customer_id, str) or not customer_id.strip():
            raise CustomerNotFoundError(str(customer_id))
        key = customer_id.strip().upper()
        if key not in self.__customers:
            raise CustomerNotFoundError(key)
        return self.__customers[key]

    # ------------------------------------------------------------------
    # Checkout
    # ------------------------------------------------------------------
    def _generate_order_id(self) -> str:
        """Membuat ID pesanan unik berbasis tanggal transaksi."""
        date_stamp = datetime.now().strftime("%Y%m%d")
        existing_ids = {order.order_id for order in self.__orders}
        seq = len(self.__orders) + 1
        candidate = f"ORD-{date_stamp}-{seq:03d}"
        while candidate in existing_ids:
            seq += 1
            candidate = f"ORD-{date_stamp}-{seq:03d}"
        return candidate

    @staticmethod
    def _normalize_cart(cart: object) -> list[tuple[str, int]]:
        """Memvalidasi bentuk keranjang dan menggabungkan produk kembar.

        Seluruh validasi dilakukan SEBELUM stok dikurangi sehingga
        keranjang rusak tidak pernah menyebabkan stok bocor.
        """
        if not isinstance(cart, (list, tuple)):
            raise ValidationError(
                "Keranjang harus berupa list pasangan (product_id, qty)."
            )
        if not cart:
            raise EmptyOrderError()

        merged: dict[str, int] = {}
        for entry in cart:
            if not (isinstance(entry, (list, tuple)) and len(entry) == 2):
                raise ValidationError(
                    "Setiap item keranjang harus berupa pasangan "
                    "(product_id, qty)."
                )
            product_id, qty = entry
            if not is_valid_int(qty) or qty <= 0:
                raise InvalidQuantityError(qty)
            if not isinstance(product_id, str) or not product_id.strip():
                raise ProductNotFoundError(str(product_id))
            key = product_id.strip().upper()
            merged[key] = merged.get(key, 0) + qty
        return list(merged.items())

    def _reserve_stock(
        self,
        cart: list[tuple[str, int]],
        reserved: list[tuple[Product, int]],
    ) -> None:
        """Mengurangi stok per item dan mencatatnya ke daftar `reserved`.

        Pencatatan dilakukan satu per satu, sehingga bila item berikutnya
        gagal, item sebelumnya tetap dapat dikembalikan.
        """
        for product_id, qty in cart:
            product = self.get_product(product_id)
            product.reduce_stock(qty)
            reserved.append((product, qty))

    @staticmethod
    def _abort_checkout(
        reserved: list[tuple[Product, int]],
        order: Order | None,
        final_status: str = "FAILED",
    ) -> None:
        """Mengembalikan stok dan menandai pesanan gagal/dibatalkan."""
        for product, qty in reserved:
            product.restore_stock(qty)
        if order is not None:
            order.status = final_status

    def _rollback_paid_order(
        self,
        order: Order,
        reserved: list[tuple[Product, int]],
        gateway: PaymentGateway,
        bill_amount: float,
    ) -> None:
        """Rollback penuh pesanan yang sudah PAID tetapi gagal disimpan."""
        self.__orders.remove(order)
        self._abort_checkout(reserved, order, final_status="CANCELLED")
        gateway.refund_payment(bill_amount)

    def _append_transaction_log(
        self, customer_label: str, provider_name: str, tx_status: str
    ) -> None:
        """Menambahkan entri log audit transaksi berstempel waktu."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.__transaction_logs.append(
            f"[{timestamp}] Checkout pelanggan={customer_label} | "
            f"gateway={provider_name} | hasil={tx_status}"
        )

    def checkout_order(
        self,
        customer_id: str,
        cart: list[tuple[str, int]],
        gateway: PaymentGateway,
    ) -> Order:
        """Memproses transaksi checkout dengan proteksi rollback atomik.

        Menerapkan struktur penanganan kesalahan `try-except-else-finally`
        secara penuh untuk menjaga konsistensi stok, pembayaran, dan data.
        Kesalahan tak terduga juga di-rollback dan dibungkus `OrderError`
        sehingga aplikasi tidak crash dan stok tidak bocor.
        """
        if not isinstance(gateway, PaymentGateway):
            raise PaymentFailedError(
                "Gateway pembayaran harus turunan PaymentGateway."
            )

        reserved: list[tuple[Product, int]] = []
        order: Order | None = None
        bill_amount: float = 0.0
        customer_label: str = str(customer_id)
        tx_status: str = "ABORTED"
        log_recorded: bool = False

        try:
            customer = self.get_customer(customer_id)
            customer_label = customer.customer_id
            normalized_cart = self._normalize_cart(cart)
            self._reserve_stock(normalized_cart, reserved)

            order = Order(
                order_id=self._generate_order_id(),
                customer=customer,
                raw_items=list(reserved),
                status="PROCESSING",
                payment_method=gateway.provider_name,
            )

            bill_amount = order.calculate_total()
            order.payment_fee = gateway.calculate_fee(bill_amount)

            # Menegakkan kontrak kembalian bool dari PaymentGateway
            payment_approved = gateway.process_payment(bill_amount)
            if payment_approved is not True:
                raise PaymentFailedError(
                    "Gateway menolak transaksi tanpa keterangan tambahan."
                )

        except PaymentError as exc:
            self._abort_checkout(reserved, order)
            tx_status = f"PAYMENT_FAILED ({exc.error_code})"
            raise

        except (InventoryError, ValidationError, OrderError) as exc:
            self._abort_checkout(reserved, order)
            tx_status = f"VALIDATION_FAILED ({exc.error_code})"
            raise

        except Exception as exc:
            self._abort_checkout(reserved, order)
            tx_status = f"UNEXPECTED_ERROR ({type(exc).__name__})"
            raise OrderError(
                f"Checkout dibatalkan karena kesalahan tak terduga: {exc}",
                error_code="ORD-099",
            ) from exc

        else:
            order.status = "PAID"
            self.__orders.append(order)
            tx_status = f"SUCCESS ({order.order_id})"
            self._append_transaction_log(
                customer_label, gateway.provider_name, tx_status
            )
            log_recorded = True
            try:
                self.save_all()
            except StorageError as exc:
                self.__transaction_logs.pop()
                log_recorded = False
                self._rollback_paid_order(
                    order, reserved, gateway, bill_amount
                )
                tx_status = f"STORAGE_FAILED ({exc.error_code})"
                raise
            return order

        finally:
            if not log_recorded:
                self._append_transaction_log(
                    customer_label, gateway.provider_name, tx_status
                )

    # ------------------------------------------------------------------
    # Laporan
    # ------------------------------------------------------------------
    def get_sales_summary(self) -> dict[str, Any]:
        """Menghitung metrik penjualan terpisah (bersih, pajak, admin)."""
        paid_orders = [o for o in self.__orders if o.status == "PAID"]
        net_sales = round(
            sum(o.calculate_subtotal() for o in paid_orders), 2
        )
        total_tax = round(
            sum(
                Order.calculate_tax(o.calculate_subtotal())
                for o in paid_orders
            ),
            2,
        )
        total_payment_fees = round(
            sum(o.payment_fee for o in paid_orders), 2
        )
        gross_transactions = round(
            sum(o.calculate_grand_total() for o in paid_orders), 2
        )
        low_stock = [
            p.product_id for p in self.__products.values() if p.is_low_stock
        ]
        return {
            "total_products": len(self.__products),
            "total_customers": len(self.__customers),
            "total_paid_orders": len(paid_orders),
            "net_sales": net_sales,
            "total_tax_collected": total_tax,
            "total_payment_fees": total_payment_fees,
            "gross_transactions": gross_transactions,
            "low_stock_products": low_stock,
            "low_stock_threshold": Product.LOW_STOCK_THRESHOLD,
        }

    # ------------------------------------------------------------------
    # Persistensi
    # ------------------------------------------------------------------
    def save_all(self) -> None:
        """Menyimpan seluruh entitas ke berkas JSON."""
        payload = {
            "products": [p.to_dict() for p in self.__products.values()],
            "customers": [c.to_dict() for c in self.__customers.values()],
            "orders": [o.to_dict() for o in self.__orders],
            "transaction_logs": self.__transaction_logs[-MAX_PERSISTED_LOGS:],
        }
        self.__storage.save_data(payload)

    def load_all(self) -> None:
        """Memuat ulang entitas secara atomik dan memvalidasi skema JSON."""
        raw = self.__storage.load_data()
        loaded_products: dict[str, Product] = {}
        loaded_customers: dict[str, Customer] = {}
        loaded_orders: list[Order] = []
        seen_order_ids: set[str] = set()

        try:
            for p_data in raw["products"]:
                prod = Product.from_dict(p_data)
                if prod.product_id in loaded_products:
                    raise DuplicateProductError(prod.product_id)
                loaded_products[prod.product_id] = prod

            for c_data in raw["customers"]:
                cust = Customer.from_dict(c_data)
                if cust.customer_id in loaded_customers:
                    raise DuplicateCustomerError(cust.customer_id)
                loaded_customers[cust.customer_id] = cust

            for o_data in raw["orders"]:
                order = Order.from_dict(
                    data=o_data,
                    customers_map=loaded_customers,
                    products_map=loaded_products,
                )
                if order.order_id in seen_order_ids:
                    raise OrderError(
                        f"Pesanan dengan ID '{order.order_id}' duplikat."
                    )
                seen_order_ids.add(order.order_id)
                loaded_orders.append(order)

            loaded_logs = list(raw["transaction_logs"])
            if not all(isinstance(entry, str) for entry in loaded_logs):
                raise ValidationError("Log transaksi harus berupa teks.")
        except (
            KeyError,
            TypeError,
            ValueError,
            ValidationError,
            InventoryError,
            OrderError,
        ) as exc:
            raise DataCorruptedError(
                str(self.__storage.filepath),
                f"Skema data tidak valid: {exc}",
            ) from exc

        self.__products = loaded_products
        self.__customers = loaded_customers
        self.__orders = loaded_orders
        self.__transaction_logs = loaded_logs

    def seed_sample_data(self) -> None:
        """Mengisi data contoh awal apabila penyimpanan masih kosong."""
        if self.__products or self.__customers:
            return

        sample_products = [
            Product(
                "PRD-001",
                "Mechanical Keyboard RGB",
                750000.0,
                10,
                "Elektronik",
            ),
            Product(
                "PRD-002", "USB-C Docking Station", 450000.0, 4, "Aksesoris"
            ),
            Product.create_discounted_product(
                product_id="PRD-003",
                name="Gaming Mouse Wireless",
                original_price=400000.0,
                discount_percent=20.0,
                stock=15,
                category="Promo",
            ),
            Product("PRD-004", "Monitor IPS 24 Inch", 2150000.0, 6, "Monitor"),
        ]
        for prod in sample_products:
            self.add_product(prod)

        sample_customers = [
            Customer("CUST-001", "Andi Pratama", "andi.pratama@unsrat.ac.id"),
            Customer("CUST-002", "Siti Rahmawati", "siti.rahma@gmail.com"),
        ]
        for cust in sample_customers:
            self.register_customer(cust)

        self.save_all()
