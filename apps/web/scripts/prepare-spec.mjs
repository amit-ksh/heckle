// Turns contracts/openapi.json into the document the TypeScript types are generated from.
// Request bodies: fields that have a server default are optional (the server fills them in).
// Responses stay strict: every field the server always sends is required.
// openapi-typescript marks defaulted properties as required, which is right for responses and wrong
// for requests, so request-only schemas lose their `default` annotations.
import { readFileSync } from "node:fs";

const refName = (r) => r?.$ref?.split("/").pop();

export function prepareSpec(contractPath) {
  const spec = JSON.parse(readFileSync(contractPath, "utf8"));
  const schemas = spec.components.schemas;

  const refsIn = (node, out = new Set()) => {
    if (!node || typeof node !== "object") return out;
    if (typeof node.$ref === "string") out.add(refName(node));
    Object.values(node).forEach((v) => refsIn(v, out));
    return out;
  };
  const closure = (names) => {
    const seen = new Set();
    const visit = (n) => {
      if (seen.has(n) || !schemas[n]) return;
      seen.add(n);
      refsIn(schemas[n]).forEach(visit);
    };
    names.forEach(visit);
    return seen;
  };

  const bodies = new Set();
  const responseRefs = new Set();
  for (const item of Object.values(spec.paths)) {
    for (const op of Object.values(item)) {
      const schema = op?.requestBody?.content?.["application/json"]?.schema;
      if (refName(schema)) bodies.add(refName(schema));
      refsIn(op?.responses).forEach((r) => responseRefs.add(r));
    }
  }
  const strict = closure(responseRefs);

  for (const name of bodies) {
    const s = schemas[name];
    if (strict.has(name) || !s?.properties) continue;
    for (const prop of Object.values(s.properties)) delete prop.default;
  }
  return spec;
}
