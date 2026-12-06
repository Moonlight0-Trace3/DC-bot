import time, datetime, aiosqlite, discord
from discord import app_commands
from discord.ext import commands

class AutoModAndLogs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.spam_tracker = {}
        self.trigger_cooldown = {}

    async def cog_load(self):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("CREATE TABLE IF NOT EXISTS automod (guild_id INT PRIMARY KEY, log_ch INT, antispam INT DEFAULT 0, panic INT DEFAULT 0)")
            await db.execute("CREATE TABLE IF NOT EXISTS badwords (guild_id INT, word TEXT, punishment TEXT, minutes INT)")
            await db.execute("CREATE TABLE IF NOT EXISTS triggers (guild_id INT, target_id INT, response TEXT)")
            await db.commit()

    setup_group = app_commands.Group(name="setup", description="Configure AutoMod, logs, panic mode, and triggers")

    @setup_group.command(name="logs", description="Set audit log channel")
    @app_commands.checks.has_permissions(administrator=True)
    async def set_logs(self, interaction: discord.Interaction, channel: discord.TextChannel):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT OR IGNORE INTO automod (guild_id) VALUES (?)", (interaction.guild.id,))
            await db.execute("UPDATE automod SET log_ch = ? WHERE guild_id = ?", (channel.id, interaction.guild.id))
            await db.commit()
        await interaction.response.send_message(f"📜 Logs set to {channel.mention}.")

    @setup_group.command(name="antispam", description="Toggle anti-spam")
    @app_commands.checks.has_permissions(administrator=True)
    async def set_antispam(self, interaction: discord.Interaction, enabled: bool):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT OR IGNORE INTO automod (guild_id) VALUES (?)", (interaction.guild.id,))
            await db.execute("UPDATE automod SET antispam = ? WHERE guild_id = ?", (int(enabled), interaction.guild.id))
            await db.commit()
        await interaction.response.send_message(f"🛡️ Anti-spam: **{enabled}**.")

    @setup_group.command(name="panic", description="Toggle raid/panic mode")
    @app_commands.checks.has_permissions(administrator=True)
    async def set_panic(self, interaction: discord.Interaction, enabled: bool):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT OR IGNORE INTO automod (guild_id) VALUES (?)", (interaction.guild.id,))
            await db.execute("UPDATE automod SET panic = ? WHERE guild_id = ?", (int(enabled), interaction.guild.id))
            await db.commit()
        await interaction.response.send_message(f"🚨 Panic mode: **{enabled}**.")

    @setup_group.command(name="banword", description="Add or remove a banned word")
    @app_commands.checks.has_permissions(administrator=True)
    async def set_banword(self, interaction: discord.Interaction, action: str, word: str, punishment: str = "delete", minutes: int = 5):
        async with aiosqlite.connect("promptly.db") as db:
            if action.lower() == "add":
                await db.execute("INSERT INTO badwords VALUES (?, ?, ?, ?)", (interaction.guild.id, word.lower(), punishment.lower(), minutes))
                msg = f"🚫 Added banned word `{word}`."
            else:
                await db.execute("DELETE FROM badwords WHERE guild_id = ? AND word = ?", (interaction.guild.id, word.lower()))
                msg = f"✅ Removed banned word `{word}`."
            await db.commit()
        await interaction.response.send_message(msg)

    @setup_group.command(name="trigger", description="Set a mention auto-reply for a user")
    @app_commands.checks.has_permissions(administrator=True)
    async def set_trigger(self, interaction: discord.Interaction, action: str, user: discord.Member, response: str = ""):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("DELETE FROM triggers WHERE guild_id = ? AND target_id = ?", (interaction.guild.id, user.id))
            if action.lower() == "add":
                await db.execute("INSERT INTO triggers VALUES (?, ?, ?)", (interaction.guild.id, user.id, response[:500]))
                msg = f"💬 Trigger saved for **{user.display_name}**."
            else:
                msg = f"🗑️ Trigger removed for **{user.display_name}**."
            await db.commit()
        await interaction.response.send_message(msg)

    @commands.hybrid_command(name="snipe", description="View recently deleted messages")
    async def snipe(self, ctx, count: int = 1):
        items = self.bot.snipe_cache.get(ctx.channel.id, [])
        if not items:
            return await ctx.send("📭 Nothing recently deleted here.")
        await ctx.send("\n".join(f"**{a}** (<t:{t}:R>): {c}" for a, c, t in items[:min(count, 5)]))

    @commands.hybrid_command(name="role", description="Give or remove a role")
    @commands.has_permissions(manage_roles=True)
    async def role_cmd(self, ctx, user: discord.Member, role: discord.Role):
        if role in user.roles:
            await user.remove_roles(role)
            await ctx.send(f"➖ Removed **{role.name}** from **{user.display_name}**.")
        else:
            await user.add_roles(role)
            await ctx.send(f"➕ Added **{role.name}** to **{user.display_name}**.")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        gid, now = message.guild.id, time.time()
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT antispam, panic FROM automod WHERE guild_id = ?", (gid,)) as cur:
                cfg = await cur.fetchone()
            async with db.execute("SELECT word, punishment, minutes FROM badwords WHERE guild_id = ?", (gid,)) as cur:
                badwords = await cur.fetchall()
        if cfg and cfg[1] and not message.author.guild_permissions.manage_messages:
            return await message.delete()
        low = message.content.lower()
        for w, punish, mins in badwords:
            if w in low and not message.author.guild_permissions.manage_messages:
                await message.delete()
                if punish == "timeout":
                    await message.author.timeout(discord.utils.utcnow() + datetime.timedelta(minutes=mins))
                return await message.channel.send(f"🚫 {message.author.mention}, word blocked.", delete_after=4)
        if cfg and cfg[0] and not message.author.guild_permissions.manage_messages:
            hist = [t for t in self.spam_tracker.get((gid, message.author.id), []) if now - t < 5] + [now]
            self.spam_tracker[(gid, message.author.id)] = hist
            if len(hist) >= 5:
                await message.author.timeout(discord.utils.utcnow() + datetime.timedelta(minutes=2))
                return await message.channel.send(f"🔇 Timed out {message.author.mention} for spam.", delete_after=4)
        if message.mentions and now - self.trigger_cooldown.get(message.channel.id, 0) >= 5:
            async with aiosqlite.connect("promptly.db") as db:
                for u in message.mentions[:3]:
                    async with db.execute("SELECT response FROM triggers WHERE guild_id = ? AND target_id = ?", (gid, u.id)) as cur:
                        trow = await cur.fetchone()
                    if trow:
                        self.trigger_cooldown[message.channel.id] = now
                        await message.channel.send(discord.utils.escape_mentions(trow[0]))

async def setup(bot):
    await bot.add_cog(AutoModAndLogs(bot))
