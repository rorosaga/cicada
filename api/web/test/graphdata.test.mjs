// G187: the web UI hands graph.js the payload the Mac app does (GraphViewModel.encode), from the same GET /graph.
import assert from "node:assert/strict";
import test from "node:test";
import { DEFAULT_FILTER, graphPayload } from "../graphdata.js";

test("a node carries the Mac app's keys, and the optional ones only when set", () => {
  const { nodes } = graphPayload({ nodes: [
    { id: "alpha-project", name: "Alpha Project", type: "project", status: "active", confidence: 0.8, tags: ["x"],
      degree: 2, isHub: false, hasPending: true, memberCount: 0, summary: "not for the canvas", quiet: false },
    { id: "a#work", name: "A", type: "person", status: "decaying", confidence: 0.5, isFacet: true, parentId: "a",
      hubId: "hub-people", observers: ["agent"], contexts: ["work"], context: "work", hasLogo: true, quiet: true },
  ], links: [] });
  assert.deepEqual(Object.keys(nodes[0]).sort(),
    ["confidence", "degree", "hasPending", "id", "isHub", "memberCount", "name", "status", "tags", "type"]);
  assert.equal(nodes[1].isFacet, true);
  assert.equal(nodes[1].parentId, "a");
  for (const key of ["hubId", "observers", "contexts", "context", "hasLogo", "quiet"]) assert.ok(key in nodes[1], key);
});

test("links and bubbles keep their shape; an empty graph is empty", () => {
  const out = graphPayload({ nodes: [], links: [{ source: "a", target: "b", label: "works on", kind: "source" }],
    bubbles: [{ id: "list:x", name: "Reading", members: ["a"], folders: [{ key: "f", name: "F" }], count: 1 }] });
  assert.deepEqual(out.links, [{ source: "a", target: "b", label: "works on" }]);
  assert.equal(out.bubbles[0].kindNoun, "pages");
  assert.deepEqual(out.bubbles[0].folders, [{ key: "f", name: "F", members: [] }]);
  assert.deepEqual(graphPayload({}), { nodes: [], links: [], bubbles: [] });
});

test("the default filter hides archived and dropped pages, as the Mac app's does", () => {
  assert.deepEqual(DEFAULT_FILTER.statuses, ["active", "decaying"]);
  assert.deepEqual(DEFAULT_FILTER.types, []);
});
