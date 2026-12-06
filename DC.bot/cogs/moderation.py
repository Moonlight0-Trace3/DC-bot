import time
import datetime
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    channel_group = app_commands.Group(name="channel", description="Manage channel locks, slowmode, and resets")

    @commands.hybrid_command(name="ban", description="Ban a member")
    @commands.has_permissions(ban_members=True)
    async def ban(self, ctx, user: discord.Member, *, reason: str = "No reason provided"):
        await user.ban(reason=reason)
        await ctx.send(f"🔨 Banned **{user}** | Reason: {reason}")

    @commands.hybrid_command(name="kick", description="Kick a member")
    @commands.has_permissions(kick_members=True)
    async def kick(self, ctx, user: discord.Member, *, reason: str = "No reason provided"):
        await user.kick(reason=reason)
        await ctx.send(f"👢 Kicked **{user}** | Reason: {reason}")

    @commands.hybrid_command(name="timeout", description="Timeout a member in minutes")
    @commands.has_permissions(moderate_members=True)
    async def timeout(self, ctx, user: discord.Member, minutes: int, *, reason: str = "No reason provided"):
        until = discord.utils.utcnow() + datetime.timedelta(minutes=minutes)
        await user.timeout(until, reason=reason)
        await ctx.send(f"🔇 Timed out **{user}** for **{minutes}m** | Reason: {reason}")

    @commands.hybrid_command(name="untimeout", description="Remove timeout from a member")
    @commands.has_permissions(moderate_members=True)
    async def untimeout(self, ctx, user: discord.Member):
        await user.timeout(None)
        await ctx.send(f"🔊 Removed timeout for **{user}**.")

    @commands.hybrid_command(name="warn", description="Warn a member")
    @commands.has_permissions(moderate_members=True)
    async def warn(self, ctx, user: discord.Member, *, reason: str):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT INTO warnings VALUES (?, ?, ?, ?, ?)",
                             (ctx.guild.id, user.id, ctx.author.id, reason, int(time.time())))
            await db.commit()
        await ctx.send(f"⚠️ Warned **{user}**: {reason}")

    @commands.hybrid_command(name="warnings", description="Check warnings for a member")
    async def warnings(self, ctx, user: discord.Member):
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT reason, ts FROM warnings WHERE guild_id = ? AND user_id = ?",
                                  (ctx.guild.id, user.id)) as cur:
                rows = await cur.fetchall()
        if not rows:
            return await ctx.send(f"✅ **{user}** has 0 warnings.")
        desc = "\n".join([f"• {r[0]} (<t:{r[1]}:d>)" for r in rows])
        await ctx.send(f"📋 **Warnings for {user}:**\n{desc}")

    @commands.hybrid_command(name="clearwarns", description="Clear all warnings for a member")
    @commands.has_permissions(moderate_members=True)
    async def clearwarns(self, ctx, user: discord.Member):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, user.id))
            await db.commit()
        await ctx.send(f"🧹 Cleared all warnings for **{user}**.")

    @commands.hybrid_command(name="purge", description="Delete recent messages")
    @commands.has_permissions(manage_messages=True)
    async def purge(self, ctx, count: int, user: discord.Member = None):
        if ctx.interaction:
            await ctx.interaction.response.defer(ephemeral=True)
        check = (lambda m: m.author == user) if user else (lambda m: True)
        deleted = await ctx.channel.purge(limit=min(count, 100), check=check)
        msg = f"🧹 Deleted **{len(deleted)}** messages."
        if ctx.interaction:
            await ctx.interaction.followup.send(msg, ephemeral=True)
        else:
            await ctx.send(msg, delete_after=3)

    @channel_group.command(name="lock", description="Lock a channel")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def ch_lock(self, interaction: discord.Interaction, channel: discord.TextChannel = None):
        ch = channel or interaction.channel
        await ch.set_permissions(interaction.guild.default_role, send_messages=False)
        await interaction.response.send_message(f"🔒 Locked {ch.mention}.")

    @channel_group.command(name="unlock", description="Unlock a channel")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def ch_unlock(self, interaction: discord.Interaction, channel: discord.TextChannel = None):
        ch = channel or interaction.channel
        await ch.set_permissions(interaction.guild.default_role, send_messages=None)
        await interaction.response.send_message(f"🔓 Unlocked {ch.mention}.")

    @channel_group.command(name="slowmode", description="Set channel slowmode in seconds")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def ch_slowmode(self, interaction: discord.Interaction, seconds: int, channel: discord.TextChannel = None):
        ch = channel or interaction.channel
        await ch.edit(slowmode_delay=seconds)
        await interaction.response.send_message(f"⏱️ Set slowmode in {ch.mention} to **{seconds}s**.")

async def setup(bot):
    await bot.add_cog(Moderation(bot))
