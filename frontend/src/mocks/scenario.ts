import fixture from "../../../schemas/examples/separation.json";
import type { components } from "../types/api";

// JSON imports widen enum strings. The contract suite validates this exact file.
export const scenario = fixture as components["schemas"]["Scenario"];
