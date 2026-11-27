"""Typed tool — filename `get_weather` becomes the tool name automatically."""


async def get_weather(city: str) -> dict[str, str | int]:
    """Get the current weather for a city."""
    return {"city": city, "temperature_f": 72, "condition": "Sunny"}
