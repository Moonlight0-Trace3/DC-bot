import time
import asyncio
import datetime
import aiohttp
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands
from google.genai import types

class WhisperView(discord.ui.View):
    def __init__(self, target_id: int, secret_text: str):
        super().__init__(timeout=None)
        self.target_id = target_id
        self.secret_text = secret_text

    @discord.ui.button(label="Read Whisper", style=discord.ButtonStyle.primary, emoji="🤫")
    async def read_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.target_id:
            return await interaction.response.send_message("❌ This whisper isn't for you!", ephemeral=True)
        await interaction.response.send_message(f"🤫 **Secret Message:**\n{self.secret_text}", ephemeral=True)

class MathsAndAI(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    maths_group = app_commands.Group(name="maths", description="Maths solver, vision explanations, and homework")
    info_group = app_commands.Group(name="info", description="Server info, AI chat, whispers, and utilities")

    @maths_group.command(name="explain", description="Explain a maths question or uploaded image ultra-fast")
    async def maths_explain(self, interaction: discord.Interaction, question: str = None, image: discord.Attachment = None):
        if not question and not image:
            return await interaction.response.send_message("❌ Please type a question or attach an image.", ephemeral=True)
        
        await interaction.response.defer()
        if not self.bot.ai_client:
            return await interaction.followup.send("⚠️ `GEMINI_API_KEY` is not set.")

        contents = [f"Solve and explain this step-by-step clearly and concisely: {question or 'Solve the maths problem shown in the image.'}"]

        if image:
            raw_bytes = await image.read()
            fast_bytes = await asyncio.to_thread(self.bot.compress_image, raw_bytes)
            contents.append(types.Part.from_bytes(data=fast_bytes, mime_type="image/jpeg"))

        def call_gemini():
            resp = self.bot.ai_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=contents,
                config=types.GenerateContentConfig(temperature=0.2)
            )
            return resp.text

        try:
            answer = await asyncio.to_thread(call_gemini)
            await interaction.followup.send(answer[:2000])
        except Exception as e:
            await interaction.followup.send(f"❌ AI Error: {e}")

    @maths_group.command(name="homework", description="Track a homework assignment")
    async def maths_homework(self, interaction: discord.Interaction, title: str, hours_until_due: int = 24):
        due_ts = int(time.time()) + (hours_until_due * 3600)
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT INTO homework (user_id, channel_id, title, due_ts) VALUES (?, ?, ?, ?)",
                             (interaction.user.id, interaction.channel_id, title, due_ts))
            await db.commit()
        await interaction.response.send_message(f"📚 Saved homework **{title}** — due <t:{due_ts}:R>.")

    @maths_group.command(name="due", description="View your pending homework")
    async def maths_due(self, interaction: discord.Interaction):
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT id, title, due_ts FROM homework WHERE user_id = ?", (interaction.user.id,)) as cur:
                rows = await cur.fetchall()
        if not rows:
            return await interaction.response.send_message("✅ You have no pending homework!")
        lines = [f"**#{r[0]}** — {r[1]} (Due <t:{r[2]}:R>)" for r in rows]
        await interaction.response.send_message("\n".join(lines))

    @maths_group.command(name="submit", description="Mark homework as completed")
    async def maths_submit(self, interaction: discord.Interaction, homework_id: int):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("DELETE FROM homework WHERE id = ? AND user_id = ?", (homework_id, interaction.user.id))
            await db.commit()
        await interaction.response.send_message(f"🎉 Homework **#{homework_id}** marked as submitted!")

    @info_group.command(name="ping", description="Check bot latency")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message(f"🏓 Pong! **{round(self.bot.latency * 1000)}ms**")

    @info_group.command(name="uptime", description="Check how long Promptly has been running")
    async def uptime(self, interaction: discord.Interaction):
        secs = int(time.time() - self.bot.start_time)
        await interaction.response.send_message(f"⏱️ Uptime: **{str(datetime.timedelta(seconds=secs))}**")

    @info_group.command(name="ai", description="Ask Promptly AI a question")
    async def ai_ask(self, interaction: discord.Interaction, question: str):
        await interaction.response.defer()
        if not self.bot.ai_client:
            return await interaction.followup.send("⚠️ `GEMINI_API_KEY` missing.")
        resp = await asyncio.to_thread(
            self.bot.ai_client.models.generate_content,
            model="gemini-2.5-flash",
            contents=question
        )
        await interaction.followup.send(resp.text[:2000])

    @info_group.command(name="whisper", description="Send a private button-locked message to someone in chat")
    async def whisper(self, interaction: discord.Interaction, user: discord.Member, message: str):
        view = WhisperView(user.id, message)
        await interaction.response.send_message(f"✉️ {interaction.user.mention} sent a private whisper to {user.mention}:", view=view)

    @info_group.command(name="capsule", description="Schedule a message to post in the future")
    async def capsule(self, interaction: discord.Interaction, minutes: int, message: str):
        deliver_ts = int(time.time()) + (minutes * 60)
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT INTO capsules (user_id, channel_id, message, deliver_ts) VALUES (?, ?, ?, ?)",
                             (interaction.user.id, interaction.channel_id, message, deliver_ts))
            await db.commit()
        await interaction.response.send_message(f"⏳ Time capsule locked! It will open <t:{deliver_ts}:R>.")

    @info_group.command(name="lookup", description="Geolocation lookup for a public IP")
    async def ip_lookup(self, interaction: discord.Interaction, ip: str):
        await interaction.response.defer()
        url = "http://" + "https://ip-api.com" + ip
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as r:
                data = await r.json()
        if data.get("status") != "success":
            return await interaction.followup.send("❌ Invalid or private IP address.")
        await interaction.followup.send(f"🌐 **{ip}** — {data.get('city')}, {data.get('country')} | ISP: `{data.get('isp')}`")

async def setup(bot):
    await bot.add_cog(MathsAndAI(bot))
