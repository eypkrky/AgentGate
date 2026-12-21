from app.database.database import engine
from app.database.setup import prepare_database

if __name__ == "__main__":
    prepare_database(engine)
    print("Telemetry tablosu güncellendi.")
