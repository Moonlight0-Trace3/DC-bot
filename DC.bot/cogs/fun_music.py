import time
import random
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

class FunAndMusic(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    casino_group = app_commands.Group(name="casino", description="Coins, daily rewards, and slots")
    music_group = app_commands.Group(name="music", description="Play direct MP3/OGG/WAV links or uploaded audio files")

    async def get_bal(self, uid: int) -> int:
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT OR IGNORE INTO economy (user_id) VALUES (?)", (uid,))
            await db.commit()
            async with db.execute("SELECT balance FROM economy WHERE user_id = ?", (uid,)) as cur:
                row = await cur.fetchone()
                return row[0]

    @casino_group.command(name="balance", description="Check your coin balance")
    async def balance(self, interaction: discord.Interaction):
        bal = await self.get_bal(interaction.user.id)
        await interaction.response.send_message(f"🪙 You have **{bal:,} coins**.")

    @casino_group.command(name="daily", description="Claim your daily 500 coins")
    async def daily(self, interaction: discord.Interaction):
        now = int(time.time())
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT OR IGNORE INTO economy (user_id) VALUES (?)", (interaction.user.id,))
            async with db.execute("SELECT balance, last_daily FROM economy WHERE user_id = ?", (interaction.user.id,)) as cur:
                bal, last = await cur.fetchone()
            if now - last < 86400:
                return await interaction.response.send_message(f"⏳ Come back <t:{last + 86400}:R> for your next daily!")
            await db.execute("UPDATE economy SET balance = ?, last_daily = ? WHERE user_id = ?", (bal + 500, now, interaction.user.id))
            await db.commit()
        await interaction.response.send_message(f"🎁 Claimed **500 daily coins**! New balance: **{bal + 500:,}**.")

    @casino_group.command(name="slots", description="Play slots (10 to 5,000 coins)")
    async def slots(self, interaction: discord.Interaction, bet: app_commands.Range[int, 10, 5000]):
        bal = await self.get_bal(interaction.user.id)
        if bet > bal:
            return await interaction.response.send_message("❌ Not enough coins!", ephemeral=True)
        symbols = ["🍒", "🍋", "🍇", "💎", "7️⃣"]
        roll = [random.choice(symbols) for _ in range(3)]
        if roll[0] == roll[1] == roll[2]:
            winnings = bet * 5
            outcome = f"🎉 **JACKPOT!** You won **{winnings:,} coins**!"
        elif roll[0] == roll[1] or roll[1] == roll[2] or roll[0] == roll[2]:
            winnings = bet * 2
            outcome = f"✨ **2 Match!** You won **{winnings:,} coins**!"
        else:
            winnings = -bet
            outcome = f"💀 You lost **{bet:,} coins**."
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("UPDATE economy SET balance = balance + ? WHERE user_id = ?", (winnings, interaction.user.id))
            await db.commit()
        await interaction.response.send_message(f"🎰 `[ {' | '.join(roll)} ]`\n{outcome}")

    @music_group.command(name="join", description="Join your voice channel")
    async def join(self, interaction: discord.Interaction):
        if not interaction.user.voice:
            return await interaction.response.send_message("❌ Join a voice channel first!", ephemeral=True)
        await interaction.user.voice.channel.connect()
        await interaction.response.send_message(f"🔊 Joined **{interaction.user.voice.channel.name}**.")

    @music_group.command(name="play", description="Play an uploaded audio file or direct audio URL")
    async def play(self, interaction: discord.Interaction, url: str = None, file: discord.Attachment = None):
        source_url = file.url if file else url
        if not source_url:
            return await interaction.response.send_message("❌ Provide a direct audio URL or upload an audio file.", ephemeral=True)
        if not interaction.guild.voice_client:
            if not interaction.user.voice:
                return await interaction.response.send_message("❌ Join a voice channel first!", ephemeral=True)
            await interaction.user.voice.channel.connect()
        vc = interaction.guild.voice_client
        if vc.is_playing():
            vc.stop()
        vc.play(discord.FFmpegPCMAudio(source_url))
        await interaction.response.send_message("🎶 Now playing audio!")

    @music_group.command(name="stop", description="Stop audio playback")
    async def stop(self, interaction: discord.Interaction):
        if interaction.guild.voice_client:
            interaction.guild.voice_client.stop()
        await interaction.response.send_message("⏹️ Stopped playback.")

    @music_group.command(name="leave", description="Disconnect from voice")
    async def leave(self, interaction: discord.Interaction):
        if interaction.guild.voice_client:
            interaction.guild.voice_client.disconnect()
        await interaction.response.send_message("👋 Left voice channel.")

async def setup(bot):
    await bot.add_cog(FunAndMusic(bot))
