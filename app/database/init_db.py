import logging
from app.database.session import engine, Base, SessionLocal, is_sqlite
from app.database.crud import init_database
from app.config import settings

logger = logging.getLogger("hackradar.init_db")

def setup_database():
    """Create all tables and seed default sources on SQLite or PostgreSQL."""
    db_type = "SQLite" if is_sqlite else "PostgreSQL"
    logger.info(f"Initializing {db_type} database schema ({settings.masked_database_url})...")

    # Creates all tables defined in Base.metadata if they don't already exist
    Base.metadata.create_all(bind=engine)
    
    db = SessionLocal()
    try:
        init_database(db)
    finally:
        db.close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s")
    setup_database()
    print("✅ Database initialized successfully.")
