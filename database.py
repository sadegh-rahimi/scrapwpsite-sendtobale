import sqlite3

DB_NAME = "bot.db"


def save_product(product):
    conn = sqlite3.connect(DB_NAME, timeout=60)
    cursor = conn.cursor()

    gallery_images = product.get("gallery_images", [])
    gallery_values = [
        gallery_images[i] if i < len(gallery_images) else ""
        for i in range(15)
    ]

    product_url = (product.get("product_url") or "").strip()
    source_site = (product.get("source_site") or "").strip()
    source_product_id = str(product.get("source_product_id") or "").strip()

    cursor.execute("""
        SELECT id
        FROM products
        WHERE product_url = ?
        LIMIT 1
    """, (product_url,))
    existing = cursor.fetchone()

    if existing:
        product_id = existing[0]

        cursor.execute("""
            UPDATE products
            SET
                source_site = ?,
                source_type = ?,
                source_product_id = ?,
                product_name = ?,
                category_name = ?,
                image_url = ?,
                short_description = ?,
                full_description = ?,
                site_name = ?,
                stock_status = ?,
                is_available = ?,
                stock_last_checked_at = CURRENT_TIMESTAMP,
                gallery_image_1 = ?,
                gallery_image_2 = ?,
                gallery_image_3 = ?,
                gallery_image_4 = ?,
                gallery_image_5 = ?,
                gallery_image_6 = ?,
                gallery_image_7 = ?,
                gallery_image_8 = ?,
                gallery_image_9 = ?,
                gallery_image_10 = ?,
                gallery_image_11 = ?,
                gallery_image_12 = ?,
                gallery_image_13 = ?,
                gallery_image_14 = ?,
                gallery_image_15 = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            source_site,
            product.get("source_type", ""),
            source_product_id,
            product.get("product_name", ""),
            product.get("category_name", ""),
            product.get("image_url", ""),
            product.get("short_description", ""),
            product.get("full_description", ""),
            product.get("site_name", ""),
            product.get("stock_status", ""),
            int(product.get("is_available", 0)),
            *gallery_values,
            product_id
        ))

        print("updated:", source_site, "-", product.get("product_name", ""))

    else:
        cursor.execute("""
            INSERT INTO products (
                source_site,
                source_type,
                source_product_id,
                product_name,
                category_name,
                image_url,
                short_description,
                full_description,
                site_name,
                product_url,
                stock_status,
                is_available,
                stock_last_checked_at,
                gallery_image_1,
                gallery_image_2,
                gallery_image_3,
                gallery_image_4,
                gallery_image_5,
                gallery_image_6,
                gallery_image_7,
                gallery_image_8,
                gallery_image_9,
                gallery_image_10,
                gallery_image_11,
                gallery_image_12,
                gallery_image_13,
                gallery_image_14,
                gallery_image_15
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, CURRENT_TIMESTAMP,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
        """, (
            source_site,
            product.get("source_type", ""),
            source_product_id,
            product.get("product_name", ""),
            product.get("category_name", ""),
            product.get("image_url", ""),
            product.get("short_description", ""),
            product.get("full_description", ""),
            product.get("site_name", ""),
            product_url,
            product.get("stock_status", ""),
            int(product.get("is_available", 0)),
            *gallery_values
        ))

        print("inserted:", source_site, "-", product.get("product_name", ""))

    conn.commit()
    conn.close()