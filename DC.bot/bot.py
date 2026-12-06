import os
import io
import time
import aiosqlite
from PIL import Image
import discord
from discord.ext import commands, tasks
from google import genai

if os.path.exists(".env"):
    for line in open(".env", encoding="utf-8"):
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ[k.strip()] = v.strip()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

ai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
START_TIME = time.time()

def compress_image_bytes(raw_bytes: bytes) -> bytes:
    """Resizes image to max 768px and compresses to JPEG in memory for 10x faster API upload."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.thumbnail((768, 768))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=75, optimize=True)
        return out.getvalue()

async def init_db():
    async with aiosqlite.connect("promptly.db") as db:
        await db.execute("CREATE TABLE IF NOT EXISTS warnings (guild_id INT, user_id INT, mod_id INT, reason TEXT, ts INT)")
        await db.execute("CREATE TABLE IF NOT EXISTS economy (user_id INT PRIMARY KEY, balance INT DEFAULT 500, last_daily INT DEFAULT 0)")
        await db.execute("CREATE TABLE IF NOT EXISTS homework (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INT, channel_id INT, title TEXT, due_ts INT)")
        await db.execute("CREATE TABLE IF NOT EXISTS capsules (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INT, channel_id INT, message TEXT, deliver_ts INT)")
        await db.commit()

class PromptlyBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(command_prefix=["?", "!", "/"], intents=intents, help_command=None)
        self.ai_client = ai_client
        self.start_time = START_TIME
        self.compress_image = compress_image_bytes
        self.snipe_cache = {}

    async def setup_hook(self):
        await init_db()
        for ext in ["cogs.maths_ai", "cogs.moderation", "cogs.fun_music", "cogs.server_events", "cogs.automod_logs", "cogs.extra_utils"]:
            await self.load_extension(ext)
        self.background_scheduler.start()
        await self.tree.sync()

    async def on_ready(self):
        print(f"✅ Promptly is ONLINE as {self.user}!")

    @tasks.loop(seconds=30)
    async def background_scheduler(self):
        now = int(time.time())
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT id, user_id, channel_id, message FROM capsules WHERE deliver_ts <= ?", (now,)) as cursor:
                rows = await cursor.fetchall()
                for cid, uid, ch_id, msg in rows:
                    ch = self.get_channel(ch_id)
                    if ch:
                        await ch.send(f"⏳ **Time Capsule from <@{uid}>:**\n{msg}")
                    await db.execute("DELETE FROM capsules WHERE id = ?", (cid,))
            await db.commit()

    @background_scheduler.before_loop
    async def before_scheduler(self):
        await self.wait_until_ready()

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        print("❌ ERROR: .env file not found or DISCORD_TOKEN is empty!")
    else:
        bot = PromptlyBot()
        bot.run(DISCORD_TOKEN)
