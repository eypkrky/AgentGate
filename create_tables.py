from app.database.database import engine, Base
from app.database.models import Agent

Base.metadata.create_all(bind = engine)

print("Veritabani tablolari basariyla olusturuldu!")