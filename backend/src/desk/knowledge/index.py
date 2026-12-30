"""Turn the articles into embeddings and keep the search table the same as the files."""
from desk import llm
from desk.knowledge import source
from desk.storage import db


async def store(conn) -> int:
    """Add or update every article, and drop the ones whose file is gone."""
    articles = await source.load()
    vectors = await llm.embed([f"{a.title}. {a.body}" for a in articles])
    for article, vector in zip(articles, vectors, strict=True):
        await conn.execute("INSERT INTO articles VALUES (%s,%s,%s,%s,%s::vector) ON CONFLICT (id) DO UPDATE SET "
                           "shop_id=excluded.shop_id, title=excluded.title, body=excluded.body, embedding=excluded.embedding",
                           (article.id, article.shop, article.title, article.body, str(vector)))
    await conn.execute("DELETE FROM articles WHERE id <> ALL(%s)", ([a.id for a in articles],))
    return len(articles)


async def reindex() -> int:
    async with db.admin() as conn:
        return await store(conn)
