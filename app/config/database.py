from motor.motor_asyncio import AsyncIOMotorClient
from app.config.settings import MONGO_URI

client = None
db = None
memory_accounts = []
memory_trades = []
memory_logs = []


async def connect_db():
    global client, db
    if not MONGO_URI:
        return None
    if client is None:
        client = AsyncIOMotorClient(MONGO_URI, serverSelectionTimeoutMS=6000)
        db = client.get_default_database()
    return db


def get_db():
    return db
