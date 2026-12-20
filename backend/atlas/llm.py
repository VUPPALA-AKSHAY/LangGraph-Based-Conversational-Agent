"""Builds the chat model for the configured provider."""
from langchain_openai import ChatOpenAI

from .settings import setting


def build_llm() -> ChatOpenAI:
    provider = setting("LLM_PROVIDER", "cloudflare").lower()
    if provider == "cloudflare":
        account_id = setting("CLOUDFLARE_ACCOUNT_ID")
        token = setting("CLOUDFLARE_API_TOKEN")
        if not account_id or not token:
            raise RuntimeError("Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in .env.")
        return ChatOpenAI(
            model=setting("CLOUDFLARE_MODEL", "@cf/ibm-granite/granite-4.0-h-micro"),
            api_key=token,
            base_url=f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
            temperature=0.2,
            max_tokens=500,
        )
    if provider == "openai":
        return ChatOpenAI(
            model=setting("OPENAI_MODEL", "gpt-4o-mini"),
            api_key=setting("OPENAI_API_KEY"),
            temperature=0.2,
            max_tokens=500,
        )
    raise RuntimeError("LLM_PROVIDER must be cloudflare or openai.")
