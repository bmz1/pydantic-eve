from pydantic_eve import define_agent

agent = define_agent(
    name="researcher",
    description="Researches destinations, neighborhoods, and local notes.",
)
