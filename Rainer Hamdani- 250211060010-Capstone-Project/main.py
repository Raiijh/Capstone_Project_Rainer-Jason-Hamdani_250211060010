"""Titik masuk utama (Entry Point) E-Commerce Inventory & Order System."""

from __future__ import annotations

from collections.abc import Callable
from getpass import getpass
from pathlib import Path
from typing import Any

from exceptions.custom_exceptions import (
    DataCorruptedError,
    ECommerceError,
    InsufficientBalanceError,
    StorageError,
)
from models.base import PaymentGateway
from models.domain import (
    CreditCardPayment,
    Customer,
    EWalletPayment,
    Order,
    Product,
)
from models.services import ECommerceService
from storage.persistence import DataStorage

RECEIPT_WIDTH = 58
NAME_WIDTH = 30


def rupiah(value: float, width: int = 20) -> str:
    """Memformat nominal rupiah rata kanan pada lebar kolom tertentu."""
    return f"{'Rp' + format(value, ',.2f'):>{width}}"


def format_order_receipt(order: Order) -> str:
    """Memformat struk transaksi pesanan untuk lapisan tampilan CLI."""
    subtotal = order.calculate_subtotal()
    tax = Order.calculate_tax(subtotal)
    grand_total = order.calculate_grand_total()
    line = "=" * RECEIPT_WIDTH
    dash = "-" * RECEIPT_WIDTH
    label_width = RECEIPT_WIDTH - 23
    rows = [
        line,
        "           STRUK TRANSAKSI E-COMMERCE SYSTEM",
        line,
        f"ID Pesanan : {order.order_id}",
        f"Tanggal    : {order.created_at}",
        f"Pelanggan  : {order.customer.name} ({order.customer.customer_id})",
        f"Metode     : {order.payment_method}",
        f"Status     : {order.status}",
        dash,
        f"{'Produk':<{NAME_WIDTH}} {'Qty':>4} {'Subtotal':>20}",
        dash,
    ]
    for item in order.items:
        name = item.product.name
        if len(name) > NAME_WIDTH:
            name = name[: NAME_WIDTH - 3] + "..."
        rows.append(
            f"{name:<{NAME_WIDTH}} {item.quantity:>4} "
            f"{rupiah(item.get_subtotal())}"
        )
    rows.extend(
        [
            dash,
            f"{'Subtotal (Penjualan Bersih)':<{label_width}}"
            f"{rupiah(subtotal, 23)}",
            f"{'PPN (11%)':<{label_width}}{rupiah(tax, 23)}",
            f"{'Biaya Admin Pembayaran':<{label_width}}"
            f"{rupiah(order.payment_fee, 23)}",
            line,
            f"{'GRAND TOTAL':<{label_width}}{rupiah(grand_total, 23)}",
            line,
        ]
    )
    return "\n".join(rows)


# ----------------------------------------------------------------------
# Simulasi eksepsi & rollback
# ----------------------------------------------------------------------
def _first_in_stock(service: ECommerceService) -> Product | None:
    """Mengambil produk pertama yang stoknya minimal 1."""
    return next((p for p in service.products.values() if p.stock >= 1), None)


def _first_customer(service: ECommerceService) -> Customer | None:
    """Mengambil pelanggan pertama yang terdaftar, atau None."""
    return next(iter(service.customers.values()), None)


def _sample_wallet(
    provider: str = "GoPay",
    phone: str = "081234567890",
    balance: float = 50_000_000.0,
) -> EWalletPayment:
    """Membuat e-wallet contoh untuk skenario simulasi."""
    return EWalletPayment(provider, phone, balance)


def _scenario_negative_price(service: ECommerceService) -> None:
    """Skenario 1: harga produk negatif ditolak saat instansiasi."""
    print("\n[Skenario 1] Uji Enkapsulasi: Input harga produk negatif")
    try:
        Product("PRD-ERR", "Produk Ilegal", -50000.0, 5)
    except ECommerceError as exc:
        print(f"  -> Eksepsi tertangkap: {exc}")


def _scenario_negative_stock(service: ECommerceService) -> None:
    """Skenario 2: setter stok menolak nilai negatif."""
    print("\n[Skenario 2] Uji Enkapsulasi: Mengubah stok menjadi negatif")
    try:
        sample = next(iter(service.products.values()), None)
        if sample is None:
            sample = Product("PRD-TMP", "Produk Uji", 10000.0, 5)
        sample.stock = -3
    except ECommerceError as exc:
        print(f"  -> Eksepsi tertangkap: {exc}")


def _scenario_over_stock(service: ECommerceService) -> None:
    """Skenario 3: pembelian melebihi stok memicu InsufficientStockError."""
    print("\n[Skenario 3] Uji Inventaris: Pesan melebihi stok tersedia")
    customer = _first_customer(service)
    product = next(iter(service.products.values()), None)
    if customer is None or product is None:
        print("  -> Lewati: data pelanggan atau produk kosong.")
        return
    try:
        wallet = _sample_wallet()
        service.checkout_order(
            customer.customer_id,
            [(product.product_id, product.stock + 50)],
            wallet,
        )
    except ECommerceError as exc:
        print(f"  -> Eksepsi tertangkap: {exc}")


def _scenario_payment_rollback(service: ECommerceService) -> None:
    """Skenario 4: saldo kurang, stok otomatis dikembalikan."""
    print("\n[Skenario 4] Uji Rollback: Saldo E-Wallet kurang saat checkout")
    customer = _first_customer(service)
    product = _first_in_stock(service)
    if customer is None or product is None:
        print("  -> Lewati: tidak ada produk berstok >= 1 untuk uji rollback.")
        return

    initial_stock = product.stock
    print(f"  -> Stok {product.product_id} sebelum checkout: {initial_stock}")
    try:
        low_wallet = _sample_wallet("OVO", "081299990000", 1000.0)
        service.checkout_order(
            customer.customer_id, [(product.product_id, 1)], low_wallet
        )
    except InsufficientBalanceError as exc:
        print(f"  -> Eksepsi tertangkap: {exc}")
        intact = product.stock == initial_stock
        status = "Utuh kembali!" if intact else "TIDAK COCOK!"
        print(
            f"  -> Stok {product.product_id} pasca-rollback : "
            f"{product.stock} ({status})"
        )
    except ECommerceError as exc:
        print(f"  -> Eksepsi lain tertangkap: {exc}")


def _scenario_invalid_card(service: ECommerceService) -> None:
    """Skenario 5: nomor kartu kredit bukan 16 digit ditolak."""
    print("\n[Skenario 5] Uji Validasi Kartu Kredit: Nomor bukan 16 digit")
    try:
        CreditCardPayment("1234-INVALID", "Andi Pratama", 10000000.0)
    except ECommerceError as exc:
        print(f"  -> Eksepsi tertangkap: {exc}")


def _scenario_malformed_cart(service: ECommerceService) -> None:
    """Skenario 6: keranjang rusak ditolak tanpa mengurangi stok."""
    print("\n[Skenario 6] Uji Keranjang Rusak: Stok tidak boleh bocor")
    customer = _first_customer(service)
    product = _first_in_stock(service)
    if customer is None or product is None:
        print("  -> Lewati: data pelanggan atau produk kosong.")
        return

    initial_stock = product.stock
    try:
        wallet = _sample_wallet("DANA", "081377770000")
        broken_cart: Any = [(product.product_id, 1), "item-rusak"]
        service.checkout_order(customer.customer_id, broken_cart, wallet)
    except ECommerceError as exc:
        print(f"  -> Eksepsi tertangkap: {exc}")
        status = "Utuh!" if product.stock == initial_stock else "BOCOR!"
        print(
            f"  -> Stok {product.product_id}: {initial_stock} -> "
            f"{product.stock} ({status})"
        )


SCENARIOS: tuple[Callable[[ECommerceService], None], ...] = (
    _scenario_negative_price,
    _scenario_negative_stock,
    _scenario_over_stock,
    _scenario_payment_rollback,
    _scenario_invalid_card,
    _scenario_malformed_cart,
)


def run_exception_simulation(service: ECommerceService) -> None:
    """Menjalankan 6 skenario pengujian eksepsi & rollback."""
    print("\n" + "=" * 60)
    print("  SIMULASI PENANGANAN EKSEPSI & ROLLBACK STOK OTOMATIS")
    print("=" * 60)
    logs_before = len(service.transaction_logs)
    for scenario in SCENARIOS:
        scenario(service)

    print("\n[Log Transaksi Terakhir dari blok finally]")
    for log_entry in service.transaction_logs[-3:]:
        print(f"  {log_entry}")

    # Log simulasi dibuang via metode service agar tidak mencemari data asli.
    service.truncate_logs(logs_before)


# ----------------------------------------------------------------------
# Tampilan & alur interaktif
# ----------------------------------------------------------------------
def display_products(service: ECommerceService) -> None:
    """Menampilkan daftar seluruh produk di inventaris."""
    print("\n--- DAFTAR PRODUK INVENTARIS ---")
    if not service.products:
        print("Belum ada produk terdaftar.")
        return
    for product in service.products.values():
        print(f"  {product}")


def display_customers(service: ECommerceService) -> None:
    """Menampilkan daftar seluruh pelanggan terdaftar."""
    print("\n--- DAFTAR PELANGGAN ---")
    if not service.customers:
        print("Belum ada pelanggan terdaftar.")
        return
    for customer in service.customers.values():
        print(f"  {customer}")


def handle_add_product(service: ECommerceService) -> None:
    """Alur interaktif penambahan produk reguler atau produk diskon."""
    print("\n[1] Produk Reguler  |  [2] Produk Diskon (@classmethod)")
    product_type = input("Pilih jenis produk (1/2): ").strip()
    if product_type not in {"1", "2"}:
        print("Pilihan jenis produk tidak valid. Harus '1' atau '2'.")
        return

    try:
        product_id = input("ID Produk (mis. PRD-005): ").strip()
        name = input("Nama Produk: ").strip()
        price = float(input("Harga Normal (Rp): ").strip())
        stock = int(input("Jumlah Stok Awal: ").strip())
        category = input("Kategori: ").strip() or "Umum"

        if product_type == "2":
            discount = float(input("Persentase Diskon (1-99%): ").strip())
            product = Product.create_discounted_product(
                product_id, name, price, discount, stock, category
            )
        else:
            product = Product(product_id, name, price, stock, category)

        service.add_product(product, persist=True)
        print(f"Sukses menambahkan: {product}")
    except (ValueError, ECommerceError) as exc:
        print(f"Gagal menambahkan produk: {exc}")


def handle_customers(service: ECommerceService) -> None:
    """Menampilkan pelanggan dan menawarkan pendaftaran pelanggan baru."""
    display_customers(service)
    if input("\nTambah pelanggan baru? (y/n): ").strip().lower() != "y":
        return
    try:
        cust_id = input("ID Pelanggan: ").strip()
        cust_name = input("Nama Lengkap: ").strip()
        cust_email = input("Email: ").strip()
        service.register_customer(
            Customer(cust_id, cust_name, cust_email), persist=True
        )
        print("Pelanggan berhasil didaftarkan.")
    except ECommerceError as exc:
        print(f"Gagal mendaftar: {exc}")


def _read_cart(service: ECommerceService) -> list[tuple[str, int]]:
    """Membaca keranjang dari input dan memvalidasi stok sejak awal."""
    cart: list[tuple[str, int]] = []
    while True:
        product_id = input("Masukkan ID Produk (atau 'selesai'): ").strip()
        if product_id.lower() == "selesai":
            return cart
        try:
            product = service.get_product(product_id)
            qty = int(input("Jumlah beli: ").strip())
            in_cart = sum(q for pid, q in cart if pid == product.product_id)
            if qty <= 0 or qty + in_cart > product.stock:
                print(
                    f"Jumlah harus 1 - {product.stock - in_cart} "
                    f"(stok tersedia {product.stock}, di keranjang "
                    f"{in_cart})."
                )
                continue
            cart.append((product.product_id, qty))
        except ValueError:
            print("Kuantitas harus berupa bilangan bulat.")
        except ECommerceError as exc:
            print(f"Item dilewati: {exc}")


def _read_gateway() -> PaymentGateway | None:
    """Membaca pilihan dan data metode pembayaran dari input."""
    print("\nPilih Metode Pembayaran:")
    print(
        f"  [1] Credit Card "
        f"(Biaya admin {CreditCardPayment.FEE_RATE:.0%})"
    )
    print("  [2] E-Wallet (Bebas biaya admin)")
    payment_choice = input("Pilihan (1/2): ").strip()
    if payment_choice not in {"1", "2"}:
        print("Pilihan metode pembayaran tidak valid. Harus '1' atau '2'.")
        return None

    if payment_choice == "1":
        card_number = getpass("Nomor Kartu (16 digit, tersembunyi): ").strip()
        card_holder = input("Nama Pemegang Kartu: ").strip()
        card_limit = float(input("Limit Kartu (Rp): ").strip())
        return CreditCardPayment(card_number, card_holder, card_limit)

    provider = input("Penyedia (GoPay/OVO/DANA): ").strip() or "GoPay"
    phone_number = input("Nomor HP E-Wallet: ").strip()
    balance = float(input("Saldo E-Wallet (Rp): ").strip())
    return EWalletPayment(provider, phone_number, balance)


def handle_checkout(service: ECommerceService) -> None:
    """Alur interaktif pembuatan pesanan dan pembayaran."""
    display_customers(service)
    customer_id = input("\nMasukkan ID Pelanggan: ").strip()
    try:
        customer = service.get_customer(customer_id)
    except ECommerceError as exc:
        print(f"Checkout dibatalkan: {exc}")
        return

    display_products(service)
    cart = _read_cart(service)
    if not cart:
        print("Keranjang kosong. Checkout dibatalkan.")
        return

    try:
        gateway = _read_gateway()
        if gateway is None:
            return
        order = service.checkout_order(customer.customer_id, cart, gateway)
        print("\nTransaksi berhasil! Berikut struk Anda:\n")
        print(format_order_receipt(order))
    except (ValueError, ECommerceError) as exc:
        print(f"\nCheckout gagal ditangani dengan aman: {exc}")


def handle_sales_report(service: ECommerceService) -> None:
    """Menampilkan ringkasan penjualan dan seluruh struk pesanan."""
    summary = service.get_sales_summary()
    threshold = summary["low_stock_threshold"]
    print("\n--- RINGKASAN PENJUALAN ---")
    print(f"Total Pesanan Lunas      : {summary['total_paid_orders']}")
    print(f"Penjualan Bersih (Net)   : Rp{summary['net_sales']:,.2f}")
    print(
        f"Total PPN Terkumpul      : "
        f"Rp{summary['total_tax_collected']:,.2f}"
    )
    print(f"Total Biaya Admin Gateway: Rp{summary['total_payment_fees']:,.2f}")
    print(f"Total Transaksi Bruto    : Rp{summary['gross_transactions']:,.2f}")
    print(
        f"Stok Menipis (<={threshold})       : "
        f"{summary['low_stock_products']}"
    )
    for order in service.orders:
        print("\n" + format_order_receipt(order))


# ----------------------------------------------------------------------
# Bootstrap & loop menu
# ----------------------------------------------------------------------
def bootstrap_service(data_file: Path) -> ECommerceService | None:
    """Membuat service dan memuat data tanpa pernah menimpa berkas rusak.

    Returns:
        Service siap pakai, atau None jika data tidak dapat dibaca dengan
        aman sehingga program harus berhenti.
    """
    service = ECommerceService(storage=DataStorage(data_file))
    try:
        service.load_all()
    except DataCorruptedError as exc:
        print(f"Peringatan pemuatan data: {exc}")
        try:
            backup = service.storage.backup_corrupted()
        except StorageError as backup_exc:
            print(f"{backup_exc}")
            print("Program dihentikan agar data tidak tertimpa.")
            return None
        print(f"Berkas rusak diamankan ke: {backup}")
        print("Memulai dengan data baru.")
    except StorageError as exc:
        print(f"{exc}")
        print("Program dihentikan agar data tidak tertimpa.")
        return None

    try:
        service.seed_sample_data()
    except ECommerceError as exc:
        print(f"Peringatan pengisian data contoh: {exc}")
    return service


def print_menu() -> None:
    """Mencetak daftar menu utama."""
    print("\n" + "=" * 54)
    print("   E-COMMERCE INVENTORY & ORDER PROCESSING SYSTEM")
    print("=" * 54)
    print("1. Lihat Katalog Produk")
    print("2. Tambah Produk (Reguler / Diskon)")
    print("3. Lihat & Daftarkan Pelanggan")
    print("4. Buat Pesanan & Checkout")
    print("5. Riwayat Pesanan & Laporan Penjualan")
    print("6. Simulasi Error & Rollback")
    print("0. Simpan & Keluar")


MENU_ACTIONS: dict[str, Callable[[ECommerceService], None]] = {
    "1": display_products,
    "2": handle_add_product,
    "3": handle_customers,
    "4": handle_checkout,
    "5": handle_sales_report,
    "6": run_exception_simulation,
}


def run_menu_loop(service: ECommerceService) -> None:
    """Menjalankan loop menu hingga pengguna memilih keluar (0)."""
    while True:
        print_menu()
        choice = input("Pilih menu (0-6): ").strip()
        if choice == "0":
            return
        action = MENU_ACTIONS.get(choice)
        if action is None:
            print("Pilihan tidak dikenali. Silakan pilih angka 0-6.")
            continue
        action(service)


def save_on_exit(service: ECommerceService) -> None:
    """Menyimpan seluruh data saat program berakhir."""
    try:
        service.save_all()
        print(f"Data tersimpan ke {service.storage.filepath}. Sampai jumpa!")
    except ECommerceError as exc:
        print(f"Gagal menyimpan data saat keluar: {exc}")


def main() -> None:
    """Fungsi utama untuk menjalankan menu interaktif CLI."""
    data_file = Path(__file__).parent / "data" / "app_data.json"
    service = bootstrap_service(data_file)
    if service is None:
        return

    try:
        run_menu_loop(service)
    except (EOFError, KeyboardInterrupt):
        print("\nInput dihentikan pengguna. Menyimpan data sebelum keluar...")
    save_on_exit(service)


if __name__ == "__main__":
    main()
