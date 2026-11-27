from pydantic_eve import define_agent

agent = define_agent(
    model="anthropic/claude-sonnet-4-6",
    name="travel-assistant",
    description="Plans trips using weather tools, on-demand skills, and a research subagent.",
    reasoning="medium",
)
