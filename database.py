"""SQLite persistence for products, request logs, and CSV dataset export."""

from __future__ import annotations

import csv
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import DATA_DIR, DB_PATH, EXPERIMENTS_DIR

SAMPLE_PRODUCTS: list[dict[str, Any]] = [
    {
        "slug": "aerobook-pro-x14",
        "name": "AeroBook Pro X14",
        "category": "Laptops",
        "tagline": "Snapdragon X Elite · 14.5\" OLED · 32GB Unified RAM",
        "description": (
            "Ultra-thin ARM64 developer workstation built for all-day battery life, "
            "whisper-quiet thermal performance, and instant wake responsiveness."
        ),
        "specs": [
            "Processor: Snapdragon X Elite 12-Core",
            "Memory: 32 GB LPDDR5x",
            "Storage: 1 TB PCIe Gen4 NVMe",
            "Display: 14.5\" 2.8K 120Hz OLED",
        ],
        "price": 1199.00,
        "original_price": 1499.00,
        "stock": 25,
        "is_flash_sale": 1,
        "badge": "FLASH DEAL",
        "accent": "laptop",
        "rating": 4.9,
        "reviews_count": 312,
    },
    {
        "slug": "nova-phone-16-ultra",
        "name": "NovaPhone 16 Ultra",
        "category": "Smartphones",
        "tagline": "6.8\" LTPO AMOLED · 200MP Periscope · 5G Flagship",
        "description": (
            "Flagship smartphone engineered with titanium framing, zero-shutter-lag "
            "computational optics, and 80W rapid charge."
        ),
        "specs": [
            "Display: 6.8\" 120Hz LTPO AMOLED",
            "Camera: 200MP Main + 5x Telephoto",
            "Storage: 512 GB UFS 4.0",
            "Battery: 5400 mAh · 80W Fast Charge",
        ],
        "price": 849.00,
        "original_price": 1099.00,
        "stock": 18,
        "is_flash_sale": 1,
        "badge": "LIMITED DROP",
        "accent": "phone",
        "rating": 4.8,
        "reviews_count": 528,
    },
    {
        "slug": "pulse-anc-studio",
        "name": "Pulse ANC Studio",
        "category": "Headphones",
        "tagline": "Adaptive Hybrid ANC · Lossless USB-C · 45h Battery",
        "description": (
            "Reference-grade wireless over-ear headphones featuring custom 40mm "
            "beryllium drivers and studio-tuned spatial audio."
        ),
        "specs": [
            "Drivers: 40mm Custom Dynamic",
            "Noise Cancelling: -48dB Hybrid ANC",
            "Battery: 45 Hours (ANC On)",
            "Connectivity: Bluetooth 5.4 + USB-C Audio",
        ],
        "price": 199.00,
        "original_price": 329.00,
        "stock": 40,
        "is_flash_sale": 1,
        "badge": "HOT SALE",
        "accent": "headphones",
        "rating": 4.7,
        "reviews_count": 891,
    },
    {
        "slug": "thinkforge-16-workstation",
        "name": "ThinkForge 16 Studio",
        "category": "Laptops",
        "tagline": "16\" Mini-LED · 64GB RAM · Dual Thunderbolt 4",
        "description": (
            "Heavy-duty creative and engineering laptop with color-calibrated Mini-LED "
            "panel and vapor-chamber cooling."
        ),
        "specs": [
            "Processor: 14-Core Mobile Workstation CPU",
            "Memory: 64 GB DDR5",
            "Storage: 2 TB NVMe SSD",
            "Display: 16\" 1600-nit Mini-LED",
        ],
        "price": 1899.00,
        "original_price": 1899.00,
        "stock": 30,
        "is_flash_sale": 0,
        "badge": "IN STOCK",
        "accent": "laptop",
        "rating": 4.8,
        "reviews_count": 147,
    },
    {
        "slug": "pixelcraft-air-5g",
        "name": "PixelCraft Air 5G",
        "category": "Smartphones",
        "tagline": "6.3\" OLED · Clean OS · All-Day Battery",
        "description": (
            "Compact, lightweight smartphone delivering smooth 120Hz scrolling, "
            "crisp low-light photography, and 5 years of security updates."
        ),
        "specs": [
            "Display: 6.3\" 120Hz OLED",
            "Memory: 12 GB LPDDR5",
            "Storage: 256 GB",
            "Weight: 168g Aluminum Unibody",
        ],
        "price": 649.00,
        "original_price": 699.00,
        "stock": 55,
        "is_flash_sale": 0,
        "badge": "BESTSELLER",
        "accent": "phone",
        "rating": 4.6,
        "reviews_count": 409,
    },
    {
        "slug": "sonicbuds-pro-3",
        "name": "SonicBuds Pro 3",
        "category": "Headphones",
        "tagline": "True Wireless · Dual-Driver Hi-Fi · IPX5",
        "description": (
            "Pocket-sized acoustic powerhouses with balanced armature tweeters, "
            "multipoint pairing, and low-latency mode."
        ),
        "specs": [
            "Architecture: Dual Planar + Dynamic",
            "Battery: 8h Buds + 28h Case",
            "Water Resistance: IPX5",
            "Codec: LDAC / AAC / SBC",
        ],
        "price": 149.00,
        "original_price": 179.00,
        "stock": 75,
        "is_flash_sale": 0,
        "badge": "TOP RATED",
        "accent": "headphones",
        "rating": 4.7,
        "reviews_count": 640,
    },
]

CSV_COLUMNS = [
    "timestamp",
    "client_id",
    "endpoint",
    "http_method",
    "response_status",
    "response_time_ms",
    "client_request_count",
    "window_request_count",
    "experiment_scenario",
    "ground_truth_label",
]


class DatabaseManager:
    """Thread-safe SQLite manager for store catalog and ML-ready request telemetry."""

    def __init__(self, db_path: Path = DB_PATH, experiments_dir: Path = EXPERIMENTS_DIR) -> None:
        self.db_path = db_path
        self.experiments_dir = experiments_dir
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.experiments_dir.mkdir(parents=True, exist_ok=True)

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            conn = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA temp_store=MEMORY;")
            self._conn = conn
        return self._conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def init_db(self) -> None:
        """Create tables if missing and seed initial products."""
        with self._lock:
            conn = self._get_conn()
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    tagline TEXT NOT NULL,
                    description TEXT NOT NULL,
                    specs_json TEXT NOT NULL,
                    price REAL NOT NULL,
                    original_price REAL NOT NULL,
                    stock INTEGER NOT NULL,
                    initial_stock INTEGER NOT NULL,
                    is_flash_sale INTEGER NOT NULL DEFAULT 0,
                    badge TEXT NOT NULL,
                    accent TEXT NOT NULL,
                    rating REAL NOT NULL DEFAULT 4.8,
                    reviews_count INTEGER NOT NULL DEFAULT 100
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS request_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    http_method TEXT NOT NULL,
                    response_status INTEGER NOT NULL,
                    response_time_ms REAL NOT NULL,
                    client_request_count INTEGER NOT NULL,
                    window_request_count INTEGER NOT NULL,
                    experiment_scenario TEXT NOT NULL,
                    ground_truth_label TEXT NOT NULL
                        CHECK(ground_truth_label IN ('normal', 'bot'))
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_request_logs_ts ON request_logs(timestamp);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_request_logs_scenario ON request_logs(experiment_scenario);"
            )

            existing_count = conn.execute("SELECT COUNT(*) FROM products;").fetchone()[0]
            if existing_count == 0:
                for item in SAMPLE_PRODUCTS:
                    conn.execute(
                        """
                        INSERT INTO products (
                            slug, name, category, tagline, description, specs_json,
                            price, original_price, stock, initial_stock, is_flash_sale,
                            badge, accent, rating, reviews_count
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            item["slug"],
                            item["name"],
                            item["category"],
                            item["tagline"],
                            item["description"],
                            json.dumps(item["specs"]),
                            item["price"],
                            item["original_price"],
                            item["stock"],
                            item["stock"],
                            item["is_flash_sale"],
                            item["badge"],
                            item["accent"],
                            item["rating"],
                            item["reviews_count"],
                        ),
                    )
            conn.commit()

    @staticmethod
    def _row_to_product(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "slug": row["slug"],
            "name": row["name"],
            "category": row["category"],
            "tagline": row["tagline"],
            "description": row["description"],
            "specs": json.loads(row["specs_json"]),
            "price": row["price"],
            "original_price": row["original_price"],
            "stock": row["stock"],
            "initial_stock": row["initial_stock"],
            "is_flash_sale": bool(row["is_flash_sale"]),
            "badge": row["badge"],
            "accent": row["accent"],
            "rating": row["rating"],
            "reviews_count": row["reviews_count"],
        }

    def list_products(
        self, category: str | None = None, flash_sale_only: bool = False
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM products WHERE 1=1"
        params: list[Any] = []
        if category and category.lower() != "all":
            query += " AND LOWER(category) = LOWER(?)"
            params.append(category)
        if flash_sale_only:
            query += " AND is_flash_sale = 1"
        query += " ORDER BY is_flash_sale DESC, id ASC;"

        with self._lock:
            conn = self._get_conn()
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_product(row) for row in rows]

    def get_product(self, product_id: int) -> dict[str, Any] | None:
        with self._lock:
            conn = self._get_conn()
            row = conn.execute("SELECT * FROM products WHERE id = ?;", (product_id,)).fetchone()
            return self._row_to_product(row) if row else None

    def purchase_product(self, product_id: int, quantity: int = 1) -> tuple[bool, str, dict[str, Any] | None]:
        """Atomically decrement stock if available."""
        if quantity < 1:
            return False, "Quantity must be at least 1.", None

        with self._lock:
            conn = self._get_conn()
            row = conn.execute("SELECT * FROM products WHERE id = ?;", (product_id,)).fetchone()
            if not row:
                return False, "Product not found.", None
            if row["stock"] < quantity:
                return False, "Out of stock.", self._row_to_product(row)

            conn.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?;",
                (quantity, product_id, quantity),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM products WHERE id = ?;", (product_id,)).fetchone()
            return True, "Purchase confirmed.", self._row_to_product(updated)

    def reset_stock(self) -> None:
        """Restore all product inventory to initial seeded quantities."""
        with self._lock:
            conn = self._get_conn()
            conn.execute("UPDATE products SET stock = initial_stock;")
            conn.commit()

    def log_request(
        self,
        *,
        timestamp: str,
        client_id: str,
        endpoint: str,
        http_method: str,
        response_status: int,
        response_time_ms: float,
        client_request_count: int,
        window_request_count: int,
        experiment_scenario: str,
        ground_truth_label: str,
    ) -> None:
        safe_label = ground_truth_label if ground_truth_label in ("normal", "bot") else "normal"
        with self._lock:
            conn = self._get_conn()
            conn.execute(
                """
                INSERT INTO request_logs (
                    timestamp, client_id, endpoint, http_method,
                    response_status, response_time_ms, client_request_count,
                    window_request_count, experiment_scenario, ground_truth_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    timestamp,
                    client_id,
                    endpoint,
                    http_method,
                    response_status,
                    round(response_time_ms, 3),
                    client_request_count,
                    window_request_count,
                    experiment_scenario,
                    safe_label,
                ),
            )
            conn.commit()

    def get_recent_logs(self, limit: int = 40) -> list[dict[str, Any]]:
        safe_limit = max(1, min(limit, 500))
        with self._lock:
            conn = self._get_conn()
            rows = conn.execute(
                "SELECT * FROM request_logs ORDER BY id DESC LIMIT ?;", (safe_limit,)
            ).fetchall()
            return [dict(row) for row in rows]

    def get_log_count(self) -> int:
        with self._lock:
            conn = self._get_conn()
            return int(conn.execute("SELECT COUNT(*) FROM request_logs;").fetchone()[0])

    def clear_logs(self) -> int:
        with self._lock:
            conn = self._get_conn()
            count = int(conn.execute("SELECT COUNT(*) FROM request_logs;").fetchone()[0])
            conn.execute("DELETE FROM request_logs;")
            conn.commit()
            return count

    def export_logs_to_csv(
        self, output_path: Path | None = None, scenario: str | None = None
    ) -> tuple[Path, int]:
        """Export recorded request logs to a CSV file in data/experiments/."""
        if output_path is None:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            output_path = self.experiments_dir / f"flashguard_experiment_{stamp}.csv"

        output_path.parent.mkdir(parents=True, exist_ok=True)
        query = f"SELECT {', '.join(CSV_COLUMNS)} FROM request_logs"
        params: list[Any] = []
        if scenario:
            query += " WHERE experiment_scenario = ?"
            params.append(scenario)
        query += " ORDER BY id ASC;"

        with self._lock:
            conn = self._get_conn()
            rows = conn.execute(query, params).fetchall()

        with output_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(CSV_COLUMNS)
            for row in rows:
                writer.writerow([row[col] for col in CSV_COLUMNS])

        return output_path, len(rows)
