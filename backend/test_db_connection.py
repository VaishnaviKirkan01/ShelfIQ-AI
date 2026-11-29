
from sqlalchemy import text
from database import engine

try:
    with engine.connect() as connection:
        print("Database connected successfully!")

        db_name = connection.execute(
            text("SELECT DB_NAME()")
        ).scalar()

        print("Connected database:", db_name)

        tables = connection.execute(
            text("""
                SELECT TABLE_NAME
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_NAME
            """)
        )

        print("\nAvailable tables:")
        for table in tables:
            print(table[0])

except Exception as e:
    print("Database connection failed!")
    print(e)
