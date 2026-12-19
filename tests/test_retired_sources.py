from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.database.schema import Source
from app.database.crud import init_database, RETIRED_SOURCES
from app.sources.registry import source_registry


def make_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def test_fresh_database_seeds_tathva_disabled():
    db = make_session()
    init_database(db)
    tathva = db.query(Source).filter_by(name="tathva").one()
    assert tathva.enabled is False


def test_existing_enabled_tathva_gets_disabled():
    # Simulates the production DB, where Tathva was seeded as enabled long ago
    db = make_session()
    db.add(Source(name="tathva", display_name="Tathva", base_url="https://api.tathva.org",
                  source_type="api", enabled=True, trust_status="trusted",
                  parser_class="TathvaSourceAdapter"))
    db.commit()

    init_database(db)

    assert db.query(Source).filter_by(name="tathva").one().enabled is False
    enabled_names = [src.name for src, _ in source_registry.get_enabled_adapters(db)]
    assert "tathva" not in enabled_names
    assert "devfolio" in enabled_names


def test_retired_list_only_touches_tathva():
    assert RETIRED_SOURCES == {"tathva"}
