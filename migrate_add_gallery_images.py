import sqlite3

DB_NAME = "bot.db"


def column_exists(cursor, table_name, column_name):
    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = cursor.fetchall()
    return any(col[1] == column_name for col in columns)


def add_column_if_not_exists(cursor, table_name, column_name):
    if column_exists(cursor, table_name, column_name):
        print(f"ستون {column_name} از قبل وجود دارد.")
        return

    cursor.execute(f"""
        ALTER TABLE {table_name}
        ADD COLUMN {column_name} TEXT
    """)

    print(f"ستون {column_name} اضافه شد.")


def main():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    table_name = "products"

    for i in range(1, 16):
        add_column_if_not_exists(cursor, table_name, f"gallery_image_{i}")

    conn.commit()
    conn.close()

    print("Migration تمام شد.")


if __name__ == "__main__":
    main()