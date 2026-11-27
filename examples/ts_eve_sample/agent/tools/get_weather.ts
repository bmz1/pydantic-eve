import { defineTool } from "eve/tools";
import { z } from "zod";

export default defineTool({
  description: "Fetch the current weather for a city.",
  inputSchema: z.object({
    city: z.string(),
    days: z.number().int().optional(),
  }),
  async execute({ city, days }) {
    return { city, days: days ?? 1, condition: "Sunny", tempF: 72 };
  },
});
