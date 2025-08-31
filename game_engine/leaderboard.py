from starlette.requests import Request

from game_engine.configuration import db, LB_KEY


async def get_leaderboard_data(db_client, key: str, limit: int = 10) -> list:
    """
    Busca e formata os dados de um leaderboard a partir de um Sorted Set no Redis.
    """
    top_users_raw = await db_client.redis.zrevrange(
        key, 0, limit - 1, withscores=True
    )

    leaderboard = []
    for rank, (user_id, score) in enumerate(top_users_raw, 1):
        profile = await db_client.redis.hgetall(f"user:{user_id}")

        if profile:
            leaderboard.append({
                "rank": rank,
                "name": profile.get("name", "Jogador Anônimo"),
                "picture": profile.get("picture", ""),
                "score": int(score)
            })

    return leaderboard


async def salvar_pontuacao_no_leaderboard(request: Request, pontuacao_final: int):
    if not db:
        return
    user = request.session.get("user")
    if not user:
        return
    user_id = f"google:{user['sub']}"
    old = await db.redis.zscore(LB_KEY, user_id)
    if old is None or pontuacao_final > old:
        await db.redis.zadd(LB_KEY, {user_id: pontuacao_final})
        await db.redis.hset(f"user:{user_id}", mapping={
            "name": user.get("name") or "",
            "picture": user.get("picture") or "",
        })
