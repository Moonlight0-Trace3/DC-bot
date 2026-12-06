import json, asyncio, aiohttp, feedparser, aiosqlite, discord
from discord import app_commands
from discord.ext import commands, tasks

class ExtraUtils(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("CREATE TABLE IF NOT EXISTS feeds (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INT, channel_id INT, url TEXT, last_entry TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS backups (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INT, name TEXT, data TEXT)")
            await db.commit()
        self.feed_loop.start()

    social_group = app_commands.Group(name="social", description="Follow YouTube channels or RSS feeds")
    backup_group = app_commands.Group(name="backup", description="Save server channels and roles")

    @commands.hybrid_command(name="membercount", description="Show member count")
    async def membercount(self, ctx):
        await ctx.send(f"👥 **{ctx.guild.name}** has **{ctx.guild.member_count:,}** members.")

    @commands.hybrid_command(name="serverinfo", description="Show server details")
    async def serverinfo(self, ctx):
        g = ctx.guild
        embed = discord.Embed(title=g.name, color=discord.Color.blurple())
        embed.add_field(name="Owner", value=str(g.owner))
        embed.add_field(name="Members", value=str(g.member_count))
        embed.add_field(name="Channels", value=str(len(g.channels)))
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="avatar", description="Get a user's avatar")
    async def avatar(self, ctx, user: discord.Member = None):
        await ctx.send((user or ctx.author).display_avatar.url)

    @commands.hybrid_command(name="whois", description="Inspect a member")
    async def whois(self, ctx, user: discord.Member = None):
        u = user or ctx.author
        embed = discord.Embed(title=str(u), color=u.color)
        embed.set_thumbnail(url=u.display_avatar.url)
        embed.add_field(name="ID", value=str(u.id))
        embed.add_field(name="Joined", value=f"<t:{int(u.joined_at.timestamp())}:R>")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="roastchat", description="Roast recent messages in chat")
    async def roastchat(self, ctx, limit: int = 20):
        if ctx.interaction:
            await ctx.interaction.response.defer()
        if not self.bot.ai_client:
            return await ctx.send("⚠️ `GEMINI_API_KEY` missing.")
        msgs = [f"{m.author.display_name}: {m.content}" async for m in ctx.channel.history(limit=min(limit, 30)) if not m.author.bot and m.content]
        resp = await asyncio.to_thread(self.bot.ai_client.models.generate_content, model="gemini-2.5-flash", contents="Lightheartedly roast this chat in 4 funny sentences:\n" + "\n".join(reversed(msgs)))
        await ctx.send(resp.text[:2000])

    @social_group.command(name="follow", description="Follow an RSS feed or YouTube channel ID")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def social_follow(self, interaction: discord.Interaction, link_or_yt_id: str, channel: discord.TextChannel):
        yt_base = "https://" + "https://youtube.com"
        url = link_or_yt_id if link_or_yt_id.startswith("http") else f"{yt_base}{link_or_yt_id}"
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT INTO feeds (guild_id, channel_id, url, last_entry) VALUES (?, ?, ?, '')", (interaction.guild.id, channel.id, url))
            await db.commit()
        await interaction.response.send_message(f"📡 Following `{url}` in {channel.mention}.")

    @tasks.loop(minutes=5)
    async def feed_loop(self):
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT id, channel_id, url, last_entry FROM feeds") as cur:
                rows = await cur.fetchall()
            async with aiohttp.ClientSession() as session:
                for fid, ch_id, url, last in rows:
                    try:
                        async with session.get(url, timeout=10) as r:
                            parsed = await asyncio.to_thread(feedparser.parse, await r.text())
                        if parsed.entries and parsed.entries[0].link != last:
                            latest = parsed.entries[0].link
                            await db.execute("UPDATE feeds SET last_entry = ? WHERE id = ?", (latest, fid))
                            if last and (ch := self.bot.get_channel(ch_id)):
                                await ch.send(f"🆕 **New Update:** {latest}")
                    except Exception:
                        pass
            await db.commit()

    @feed_loop.before_loop
    async def before_feeds(self):
        await self.bot.wait_until_ready()

    @backup_group.command(name="save", description="Save server roles and channels")
    @app_commands.checks.has_permissions(administrator=True)
    async def backup_save(self, interaction: discord.Interaction, name: str):
        data = {"roles": [r.name for r in interaction.guild.roles if not r.is_default()], "channels": [c.name for c in interaction.guild.text_channels]}
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT INTO backups (guild_id, name, data) VALUES (?, ?, ?)", (interaction.guild.id, name, json.dumps(data)))
            await db.commit()
        await interaction.response.send_message(f"💾 Saved backup **{name}**.")

async def setup(bot):
    await bot.add_cog(ExtraUtils(bot))
