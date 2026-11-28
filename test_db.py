
import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL not found in .env")

try:
    print("Connecting to Supabase PostgreSQL...")

    with psycopg.connect(
        DATABASE_URL,
        connect_timeout=15
    ) as conn:

        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    current_database(),
                    current_user,
                    version();
            """)

            database, user, version = cur.fetchone()

            print("\nSUCCESS: Connected to Supabase!")
            print("Database:", database)
            print("User:", user)
            print("PostgreSQL:", version.split(",")[0])

except Exception as e:
    print("\nCONNECTION FAILED!")
    print(type(e).__name__, str(e))
