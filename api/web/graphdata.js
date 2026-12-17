// The graph's payload (G187): what the Mac app sends graph.js, built the same way from the same `GET /graph`
// (GraphViewModel.encode: nodeDict, linkDict and bubbleDict), so the canvas draws one memory the same on every screen.

function nodeDict(node) {
  const d = {
    id: node.id,
    name: node.name,
    type: node.type || "unknown",
    status: node.status,
    confidence: node.confidence,
    tags: node.tags || [],
    degree: node.degree || 0,
    isHub: Boolean(node.isHub),
    hasPending: Boolean(node.hasPending),
    memberCount: node.memberCount || 0,
  };
  if (node.hubId) d.hubId = node.hubId;
  if (node.observers && node.observers.length) d.observers = node.observers;
  if (node.contexts && node.contexts.length) d.contexts = node.contexts;
  if (node.isFacet) {
    d.isFacet = true;
    if (node.parentId) d.parentId = node.parentId;
  }
  if (node.context) d.context = node.context;
  if (node.hasLogo) d.hasLogo = true;
  if (node.quiet) d.quiet = true; // an imported page not mentioned yet: dimmed and ringed (owner, 2026-10-20)
  return d;
}

function linkDict(link) {
  const d = { source: link.source, target: link.target, label: link.label };
  if (link.context) d.context = link.context;
  if (link.claimId) d.claimId = link.claimId;
  return d;
}

function bubbleDict(bubble) {
  const d = {
    id: bubble.id,
    name: bubble.name,
    kindNoun: bubble.kindNoun || "pages",
    count: bubble.count || 0,
    members: bubble.members || [],
    folders: (bubble.folders || []).map((f) => ({ key: f.key, name: f.name, members: f.members || [] })),
    outside: bubble.outside || [],
  };
  if (bubble.mark) d.mark = bubble.mark;
  if (bubble.pageId) d.pageId = bubble.pageId;
  return d;
}

export function graphPayload(graph) {
  return {
    nodes: (graph.nodes || []).map(nodeDict),
    links: (graph.links || []).map(linkDict),
    bubbles: (graph.bubbles || []).map(bubbleDict),
  };
}

// The Mac app's default filter (GraphFilter.jsPayload): every type, archived and dropped pages hidden, no other axis.
export const DEFAULT_FILTER = Object.freeze({
  minConfidence: 0,
  minDegree: 0,
  types: [],
  statuses: ["active", "decaying"],
  tags: [],
  contexts: [],
  observers: [],
  showLogos: false,
  byMeaning: false,
});
