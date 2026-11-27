import { defineAgent } from "eve";

export default defineAgent({
  model: "anthropic/claude-sonnet-4-6",
  reasoning: "high",
  description: "Weather helper originally authored in TypeScript eve.dev.",
});
