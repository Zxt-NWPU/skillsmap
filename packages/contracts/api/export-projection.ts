import schema from "../schemas/skillsmap.schema.json" with { type: "json" };
type Shape = {
  $ref?: string;
  anyOf?: Shape[];
  type?: string | string[];
  const?: unknown;
  enum?: unknown[];
  properties?: Record<string, Shape>;
  required?: string[];
  items?: Shape;
};
const definitions = schema.$defs as unknown as Record<string, Shape>;
const invalid = () => new Error("导出数据字段异常，请刷新后重试。");
/** Select only canonical schema fields. This does not replace server validation. */
export function projectContract(definition: string, value: unknown): unknown {
  const visit = (shape: Shape, value: unknown): unknown => {
    if (!shape) throw invalid();
    if (shape.$ref)
      return visit(definitions[shape.$ref.split("/").at(-1)!], value);
    if (shape.anyOf) {
      for (const option of shape.anyOf) {
        try {
          return visit(option, value);
        } catch {
          /* Try nullable alternative. */
        }
      }
      throw invalid();
    }
    if ("const" in shape && value !== shape.const) throw invalid();
    if (shape.enum && !shape.enum.includes(value)) throw invalid();
    if (shape.type === "object") {
      if (!value || typeof value !== "object" || Array.isArray(value))
        throw invalid();
      const input = value as Record<string, unknown>,
        result: Record<string, unknown> = {};
      for (const key of shape.required ?? [])
        if (!Object.hasOwn(input, key)) throw invalid();
      for (const [key, child] of Object.entries(shape.properties ?? {}))
        if (Object.hasOwn(input, key)) result[key] = visit(child, input[key]);
      return result;
    }
    if (shape.type === "array") {
      if (!Array.isArray(value) || !shape.items) throw invalid();
      return value.map((item) => visit(shape.items!, item));
    }
    if (shape.type === "null" && value !== null) throw invalid();
    if (shape.type === "string" && typeof value !== "string") throw invalid();
    if (shape.type === "boolean" && typeof value !== "boolean") throw invalid();
    if (shape.type === "number" || shape.type === "integer") {
      if (
        typeof value !== "number" ||
        !Number.isFinite(value) ||
        (shape.type === "integer" && !Number.isInteger(value))
      )
        throw invalid();
    }
    if (typeof value === "object" && value !== null) throw invalid();
    return value;
  };
  return visit(definitions[definition], value);
}
