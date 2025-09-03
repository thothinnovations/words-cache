from typing import Optional


def _ctx_id(ctx: dict) -> Optional[int]:
    v = ctx.get("synonyms_context_id") or ctx.get("id")
    try:
        return int(v) if v is not None else None
    except Exception:
        return None


def ctx_valido(ctx: dict, reported_context_ids: set) -> bool:
    if not isinstance(ctx, dict):
        return False
    contextId = _ctx_id(ctx)
    if not contextId or contextId in reported_context_ids:
        return False
    mw = ctx.get("main_word")
    if not isinstance(mw, str) or not mw.strip():
        return False
    rl = ctx.get("related_words") or []
    if not isinstance(rl, list) or not any(isinstance(x, str) and x.strip() for x in rl):
        return False
    return True


def get_contexto_da_rodada(ctx: dict | None) -> dict:
    """Extrai os dados necessários do contexto para a rodada atual do jogo."""
    ctx = ctx or {}
    context_id = (
        ctx.get("antonyms_context_id") or
        ctx.get("synonyms_context_id") or
        ctx.get("id")
    )
    return {
        "context_id": context_id,
        "context_number": ctx.get("context_number"),
        "context_tip": ctx.get("context_tip") or "—",
    }